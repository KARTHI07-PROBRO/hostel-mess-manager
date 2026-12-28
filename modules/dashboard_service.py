"""Read-only, authorized dashboard snapshots. All dates use the hostel's local calendar."""
from calendar import monthrange
from datetime import date, datetime, timedelta

from modules.wastage import classify, summary
from modules.menu import items
from modules.estimation import calculate
from database.database import connection
from database.operations import count_active_students, get_student

MEALS = ("Breakfast", "Lunch", "Dinner")
PERIODS = ("Today", "Yesterday", "This Week", "This Month", "Custom Date Range")
DEFAULT = ("Today", "All Meals", "", "")


def period(choice, today, start="", end=""):
    if choice == "Today":
        return today, today
    if choice == "Yesterday":
        day = today - timedelta(days=1)
        return day, day
    if choice == "This Week":
        monday = today - timedelta(days=today.weekday())
        return monday, monday + timedelta(days=6)
    if choice == "This Month":
        return today.replace(day=1), today.replace(day=monthrange(today.year, today.month)[1])
    if choice != "Custom Date Range":
        raise ValueError("Unknown period")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or first.isoformat() != start or last.isoformat() != end:
        raise ValueError("Use ordered YYYY-MM-DD dates.")
    return first, last


def summarize(rows):
    totals = summary([dict(r) for r in rows])
    measured = totals["measured"]
    prepared = sum(r["prepared"] is not None for r in rows)
    status = totals["severity"] if rows else "N/A"
    if prepared != len(rows):
        status = "Not Recorded" if not prepared else "Incomplete"
    elif measured != len(rows):
        status = "Pending" if not measured else "Incomplete"
    return dict(confirmed=sum(r["confirmed"] for r in rows),
                attended=sum(r["attended"] for r in rows),
                finalized=sum(r["finalized"] for r in rows),
                prepared=totals["prepared"], wasted=totals["wasted"],
                percent=float(totals["percent"]) if totals["percent"] is not None else None,
                status=status, loss=totals["loss"], measured=measured, preparations=prepared, scheduled=len(rows))


def admin(auth, filters=DEFAULT, today=None):
    choice, kind, start, end = filters
    first, last = period(choice, today or auth.clock().astimezone().date(), start, end)
    if kind not in ("All Meals", *MEALS):
        raise ValueError("Invalid meal")
    with connection(auth.path, "ro") as db:
        db.execute("BEGIN")
        account = auth._check(db, "Admin dashboard")
        active = count_active_students(db)
        from modules.prediction import compact
        upcoming,accuracy=compact(db,auth.clock().astimezone().replace(tzinfo=None))
        rating=db.execute("SELECT avg(rating),count(*) FROM feedback").fetchone()
        # One row per service. Do not multiply weights by the number of bookings.
        rows = db.execute("""
            SELECT m.meal_type, m.food_items, m.is_cancelled,
                   p.expected_count,p.serving_grams,p.buffer_pct,p.prepared_kg,
                   count(CASE WHEN a.booking_status='Confirmed' THEN 1 END) confirmed,
                   count(CASE WHEN a.attended=1 THEN 1 END) attended,
                   count(a.attended) finalized,
                   CAST(round(p.prepared_kg*1000) AS INTEGER) prepared,
                   CAST(round(w.wasted_kg*1000) AS INTEGER) wasted,
                   w.basis_paise rate
            FROM menu m
            LEFT JOIN attendance a USING(menu_id)
            LEFT JOIN food_preparation p USING(menu_id)
            LEFT JOIN food_wastage w USING(preparation_id)
            WHERE m.meal_date BETWEEN ? AND ? AND (?='All Meals' OR m.meal_type=?)
            GROUP BY m.menu_id""", (first.isoformat(), last.isoformat(), kind, kind)).fetchall()
    cancelled = {r['meal_type'] for r in rows if r['is_cancelled']}
    rows = [r for r in rows if not r['is_cancelled'] or r['prepared'] is not None]
    groups = []
    for meal in MEALS if kind == "All Meals" else (kind,):
        subset = [r for r in rows if r["meal_type"] == meal]
        menu = (" • ".join(items(subset[0]["food_items"])) if first == last else f"{len(subset)} services") if subset else "No menu"
        preparation = None
        if len(subset)==1 and subset[0]["serving_grams"] is not None:
            r = subset[0]
            preparation = calculate(r["expected_count"],r["serving_grams"],r["buffer_pct"],r["prepared_kg"])["indicator"]
        groups.append(dict(meal=meal, menu=menu, cancelled=meal in cancelled and not subset,
                           preparation=preparation, **summarize(subset)))
    return dict(upcoming=upcoming,accuracy=accuracy,satisfaction=tuple(rating),name=account["full_name"] or account["username"], active=active,
                first=first, last=last, groups=groups, **summarize(rows))


def profile(auth):
    with connection(auth.path, "ro") as db:
        db.execute("BEGIN")
        account = auth._check(db, "Settings")
        details = dict(get_student(db, account["student_id"])) if account["student_id"] else {}
        return dict(username=account["username"], role=account["role"],
                    name=details.get("full_name") or account["full_name"] or account["username"],
                    **details)


def booking(row, now):
    if not row:
        return "Menu Not Available"
    if "is_cancelled" in row.keys() and row["is_cancelled"]:
        return "Cancelled"
    if row["booking_status"]:
        return row["booking_status"]
    deadline = datetime.fromisoformat(row["booking_deadline"])
    if deadline.tzinfo:
        deadline = deadline.astimezone().replace(tzinfo=None)
    return "Booking Closed" if now >= deadline else "Not Booked"


def student(auth, now=None):
    now = now or auth.clock().astimezone().replace(tzinfo=None)
    day = now.date()
    first, last = period("This Month", day)
    today = day.isoformat()
    with connection(auth.path, "ro") as db:
        db.execute("BEGIN")
        account = auth._check(db, "Student dashboard")
        sid = account["student_id"]
        from modules.feedback_requests import pending
        awaiting=len(pending(db,sid,auth.clock()))
        person = dict(get_student(db, sid), username=account["username"])
        stats = db.execute("""
            SELECT count(CASE WHEN meal_date=? THEN 1 END) confirmed,
                   count(CASE WHEN meal_date BETWEEN ? AND ? AND attended=1 AND (attendance_version=0 OR finalized_at IS NOT NULL) THEN 1 END) monthly,
                   count(CASE WHEN meal_date>? THEN 1 END) upcoming,
                   count(CASE WHEN attended=1 AND (attendance_version=0 OR finalized_at IS NOT NULL) THEN 1 END) present,
                   count(CASE WHEN attendance_version=0 OR finalized_at IS NOT NULL THEN attended END) eligible
            FROM attendance JOIN menu USING(menu_id)
            WHERE student_id=? AND is_cancelled=0 AND booking_status='Confirmed'""",
            (today, first.isoformat(), last.isoformat(), today, sid)).fetchone()
        menu = db.execute("""
            SELECT meal_date,meal_type,food_items,booking_deadline,booking_status,attended,is_cancelled
            FROM menu LEFT JOIN attendance ON attendance.menu_id=menu.menu_id AND student_id=?
            WHERE meal_date>=? AND (is_cancelled=0 OR meal_date=?) ORDER BY meal_date,
            CASE meal_type WHEN 'Breakfast' THEN 1 WHEN 'Lunch' THEN 2 ELSE 3 END LIMIT 6""",
            (sid, today, today)).fetchall()
        history = db.execute("""
            SELECT meal_date,meal_type,attended FROM attendance JOIN menu USING(menu_id)
            WHERE student_id=? AND is_cancelled=0 AND (attendance_version=0 OR finalized_at IS NOT NULL) AND attended IS NOT NULL AND booking_status='Confirmed'
            ORDER BY meal_date DESC, CASE meal_type WHEN 'Dinner' THEN 1 WHEN 'Lunch' THEN 2 ELSE 3 END
            LIMIT 5""", (sid,)).fetchall()
    menu = [dict(r, food_items=" • ".join(items(r["food_items"]))) for r in menu]
    current = {row["meal_type"]: row for row in menu if row["meal_date"] == today}
    meals = []
    for meal in MEALS:
        row = current.get(meal)
        meals.append(dict(meal=meal, status=booking(row, now), record=row))
    return dict(awaiting=awaiting,person=person, name=person["full_name"], meals=meals, history=history,
                schedule=[r for r in menu if r["meal_date"] > today][:3],
                percent=100 * stats["present"] / stats["eligible"] if stats["eligible"] else None,
                **stats)
