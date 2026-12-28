"""Administrator-only registration, directory queries and account lifecycle."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from database import operations as op
from database.database import connection, transaction
from modules.authentication import temporary_password
from modules.password_manager import Denied, hash_password

PAGE = "Student Management"
FIELDS = ("registration_number", "full_name", "room_number", "department", "academic_year", "username")
LIMITS = dict(zip(FIELDS, (64, 160, 32, 180, 9, 64)))
SORT = {"Name": "s.full_name COLLATE NOCASE", "Registration": "s.registration_number",
        "Room": "s.room_number COLLATE NOCASE", "Year": "s.academic_year",
        "Date added": "s.created_at", "Status": "u.is_active"}
SOURCE = " FROM students s JOIN users u USING(user_id) WHERE u.role='student'"
PUBLIC = """SELECT s.student_id,s.user_id,s.registration_number,s.full_name,s.room_number,
            s.department,s.academic_year,s.created_at,u.username,u.is_active,u.last_login"""
SIZES = (10, 25, 50, 100)


class Invalid(Denied):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("Check the highlighted fields.")


@dataclass(frozen=True)
class Query:
    search: str = ""
    department: str = ""
    year: int = 0
    status: str = "All accounts"
    sort: str = "Name"
    descending: bool = False
    size: int = 10
    page: int = 1


@contextmanager
def reader(auth):
    with connection(auth.path, "ro") as db:
        db.execute("BEGIN")
        auth._check(db, PAGE)
        yield db


def _student(db, sid):
    row = db.execute(PUBLIC + SOURCE + " AND s.student_id=?", (sid,)).fetchone()
    if not row:
        raise Denied("Student unavailable. Refresh the directory.")
    return dict(row)


def _validate(db, fields, uid=None):
    if set(fields) - set(FIELDS):
        raise Denied("Unsupported registration field.")
    values = {key: str(fields.get(key) or "").strip() for key in FIELDS}
    errors = {}
    for key, value in values.items():
        if not value:
            errors[key] = "Required"
        elif len(value) > LIMITS[key] or any(ord(c)<32 for c in value):
            errors[key] = f"Use up to {LIMITS[key]} printable characters."
    year = values["academic_year"]
    if not year.isdecimal() or len(year) > 9 or int(year) < 1:
        errors["academic_year"] = "Enter a positive year number."
    for key in ("username", "registration_number"):
        value = values[key]
        if db.execute("""SELECT user_id FROM users WHERE username=? AND user_id IS NOT ?
                         UNION ALL SELECT user_id FROM students
                         WHERE registration_number=? AND user_id IS NOT ?""",
                      (value, uid, value, uid)).fetchone():
            errors[key] = "Already used by another account."
    if errors:
        raise Invalid(errors)
    values["academic_year"] = int(year)
    return values


def _profile_values(values):
    return tuple(values[key] for key in FIELDS[:-1])


def register(auth, fields):
    """The caller must show the returned secret once, without logging it."""
    with transaction(auth.path) as db:
        auth._check(db, PAGE)
        values = _validate(db, fields)
        secret, expiry = temporary_password(auth.clock())
        uid = op.create_user(db, values["username"], hash_password(secret), "student")
        db.execute("""UPDATE users SET full_name=?,must_change_password=1,
                      temporary_password_expires_at=?,password_changed_at=CURRENT_TIMESTAMP
                      WHERE user_id=?""", (values["full_name"], expiry, uid))
        sid = op.add_student(db, uid, *_profile_values(values))
    return sid, secret


def edit(auth, sid, fields, *, confirmed=False):
    with transaction(auth.path) as db:
        auth._check(db, PAGE)
        old = _student(db, sid)
        values = _validate(db, fields, old["user_id"])
        if not confirmed and any(old[k] != values[k] for k in ("username", "registration_number")):
            raise Denied("Confirm changes to login identifiers.")
        db.execute("""UPDATE users SET username=?,full_name=?,updated_at=CURRENT_TIMESTAMP
                      WHERE user_id=? AND role='student'""",
                   (values["username"], values["full_name"], old["user_id"]))
        op.update_student(db, sid, *_profile_values(values))


def set_active(auth, sid, active):
    if type(active) is not bool:
        raise ValueError("Invalid status")
    with transaction(auth.path) as db:
        auth._check(db, PAGE)
        old = _student(db, sid)
        if not active:
            from modules import menu
            from modules.estimation import eligible
            now = menu.now(auth)
            rows = db.execute("""SELECT m.* FROM menu m JOIN attendance a USING(menu_id)
                WHERE student_id=? AND booking_status='Confirmed' AND attended IS NULL
                AND finalized_at IS NULL AND is_cancelled=0""",(sid,)).fetchall()
            for row in rows:
                meal = menu.unpack(row)
                mid = meal["menu_id"]
                if menu.bounds(meal)[0] <= now:
                    # This confirmed booking was still active when service began.
                    if old["is_active"]:
                        db.execute("""UPDATE attendance SET eligible_at_service=1
                            WHERE student_id=? AND menu_id=?""",(sid,mid))
                else:
                    if menu.local(meal["booking_deadline"])<=now and meal["cutoff_count"] is None:
                        db.execute("UPDATE menu SET cutoff_count=? WHERE menu_id=?",(eligible(db,mid),mid))
                    op.cancel_booking(db,sid,mid)
        op.set_active(db, old["user_id"], active)


def details(auth, sid):
    with reader(auth) as db:
        data = _student(db, sid)
        counts = db.execute("""SELECT count(*) total,
            count(CASE WHEN booking_status='Confirmed' THEN 1 END) confirmed,
            count(CASE WHEN booking_status='Cancelled' THEN 1 END) cancelled,
            count(CASE WHEN attended=1 AND (attendance_version=0 OR finalized_at IS NOT NULL) THEN 1 END) attended,
            count(CASE WHEN booking_status='Confirmed' AND (attendance_version=0 OR finalized_at IS NOT NULL) THEN attended END) eligible
            FROM attendance JOIN menu USING(menu_id) WHERE student_id=?""", (sid,)).fetchone()
        data.update(counts)
        data["percent"] = 100*counts["attended"]/counts["eligible"] if counts["eligible"] else None
        return data


def directory(auth, query=Query()):
    with reader(auth) as db:
        if (query.sort not in SORT or query.size not in SIZES or query.page < 1
                or query.status not in ("All accounts", "Active", "Inactive")):
            raise ValueError("Invalid directory options")
        db.create_function("fold", 1, str.casefold)
        stats = db.execute("""SELECT count(*) total,coalesce(sum(is_active),0) active,
            count(CASE WHEN strftime('%Y-%m',s.created_at,'localtime')=?
                  THEN 1 END) added""" + SOURCE, (datetime.now().strftime("%Y-%m"),)).fetchone()
        where, args = SOURCE, []
        if query.search.strip():
            columns = ("s.full_name", "s.registration_number", "s.room_number", "s.department", "u.username")
            where += " AND (" + " OR ".join(f"instr(fold({col}),?)" for col in columns) + ")"
            args.extend([query.search.strip().casefold()] * len(columns))
        if query.department:
            where += " AND s.department=?"
            args.append(query.department)
        if query.year:
            where += " AND s.academic_year=?"
            args.append(query.year)
        if query.status != "All accounts":
            where += " AND u.is_active=?"
            args.append(query.status == "Active")
        count = db.execute("SELECT count(*)" + where, args).fetchone()[0]
        pages = max(1, (count + query.size - 1)//query.size)
        page = min(query.page, pages)
        direction = "DESC" if query.descending else "ASC"
        offset = (page-1)*query.size
        sql = PUBLIC + where + f" ORDER BY {SORT[query.sort]} {direction},s.student_id {direction} LIMIT ? OFFSET ?"
        records = [dict(row) for row in db.execute(sql, (*args, query.size, offset))]
        departments = [r[0] for r in db.execute("SELECT DISTINCT department FROM students ORDER BY department COLLATE NOCASE")]
        years = [r[0] for r in db.execute("SELECT DISTINCT academic_year FROM students ORDER BY academic_year")]
        return dict(total=stats["total"], active=stats["active"], inactive=stats["total"]-stats["active"],
                    added=stats["added"], rows=records, count=count, pages=pages, page=page,
                    offset=offset, departments=departments, years=years)
