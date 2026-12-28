"""Admin-managed, non-overlapping review windows. All comparisons use UTC."""
from datetime import datetime, timezone, timedelta
import sqlite3

from database.database import connection, transaction
from modules import menu
from modules.password_manager import Denied

ADMIN = "Feedback"
STUDENT = "Food feedback"
PRESETS = ("1 hour", "6 hours", "12 hours", "24 hours", "Custom deadline")
LIVE = "status IN ('Scheduled','Active') AND opens_at<=? AND closes_at>?"


def instant(value):
    """Interpret form values in the hostel computer's local zone."""
    try:
        if isinstance(value, str):
            if len(value)<16:
                raise ValueError
            value=datetime.fromisoformat(value)
        if not isinstance(value,datetime):
            raise ValueError
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError, OSError):
        raise Denied("Enter a local date and time as YYYY-MM-DD HH:MM.")


def local(stamp):
    return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M")


def remaining(row,now):
    seconds=max(0,int((datetime.fromisoformat(row["closes_at"])-now).total_seconds()))
    return f"{seconds//3600}h {seconds//60%60:02}m {seconds%60:02}s"


def state(row,stamp):
    if row["status"] in ("Closed","Cancelled","Expired"):
        return row["status"]
    if stamp>=row["closes_at"]:
        return "Expired"
    return "Scheduled" if stamp<row["opens_at"] else "Active"


def active(db,mid,stamp):
    return db.execute("SELECT * FROM feedback_requests WHERE menu_id=? AND "+LIVE,
                      (mid,stamp,stamp)).fetchone()


def _write(db,sql,args):
    try:
        return db.execute(sql,args).lastrowid
    except sqlite3.IntegrityError as error:
        if "Overlapping" in str(error):
            raise Denied("Another feedback request overlaps this time for the same meal.") from error
        raise


def create(auth,day,kind,title,instructions="",opens=None,preset="24 hours",closes=None):
    with transaction(auth.path) as db:
        owner=auth._check(db,ADMIN)["user_id"]
        if (not isinstance(title,str) or not 1<=len(title.strip())<=120 or
            not isinstance(instructions,str) or len(instructions)>500 or
            "\x00" in title+instructions or preset not in PRESETS):
            raise Denied("Enter a title of 1–120 characters, instructions up to 500 and a deadline.")
        row=db.execute("SELECT * FROM menu WHERE meal_date=? AND meal_type=? AND is_cancelled=0",
                       (str(day),kind)).fetchone()
        if not row:
            raise Denied("Select an existing, non-cancelled meal.")
        now=instant(auth.clock())
        start=now if opens is None else instant(opens)
        end=instant(closes) if preset==PRESETS[-1] else instant(
            datetime.fromisoformat(start)+timedelta(hours=int(preset.split()[0])))
        if start<now or end<=start:
            raise Denied("Choose a future opening or Open now, then a later deadline.")
        if start<instant(menu.bounds(menu.unpack(row))[1]):
            raise Denied("Open feedback only after the meal has ended.")
        return _write(db,"""INSERT INTO feedback_requests
            (menu_id,title,instructions,opens_at,closes_at,status,created_by,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",(row["menu_id"],title.strip(),instructions.strip(),start,end,
            "Active" if start==now else "Scheduled",owner,now))


def change(auth,rid,action,deadline=None):
    with transaction(auth.path) as db:
        auth._check(db,ADMIN)
        row=db.execute("SELECT * FROM feedback_requests WHERE request_id=?",(rid,)).fetchone()
        if not row:
            raise Denied("Request unavailable. Refresh the list.")
        now=instant(auth.clock())
        status=state(row,now)
        start,end=row["opens_at"],row["closes_at"]
        if action=="Open" and status=="Scheduled":
            meal=menu._get(db,row["menu_id"])
            if meal["is_cancelled"] or instant(menu.bounds(meal)[1])>now:
                raise Denied("The selected service must end before opening.")
            start,status=now,"Active"
        elif action=="Close" and status=="Active":
            status="Closed"
        elif action=="Cancel" and status in ("Scheduled","Active"):
            status="Cancelled"
        elif action=="Extend" and status in ("Scheduled","Active"):
            if instant(deadline)<=end:
                raise Denied("The new deadline must be later than the current one.")
            end=instant(deadline)
        else:
            raise Denied("This action is unavailable. Refresh the request status.")
        _write(db,"UPDATE feedback_requests SET opens_at=?,closes_at=?,status=? WHERE request_id=?",
               (start,end,status,rid))


def inbox(db,sid,now):
    """Return only request keys and deadlines belonging to this student's roll."""
    from modules.feedback import MEAL,completed,editable
    stamp=instant(now)
    rows=db.execute("SELECT "+MEAL+""",q.request_id,q.closes_at,f.feedback_id,
        f.request_id AS answered_for,f.created_at
        FROM feedback_requests q JOIN menu m USING(menu_id)
        JOIN attendance a ON a.menu_id=q.menu_id
        LEFT JOIN feedback f ON f.menu_id=q.menu_id AND f.student_id=a.student_id
        WHERE a.student_id=? AND a.booking_status='Confirmed' AND a.attended=1
        AND m.is_cancelled=0 AND m.finalized_at IS NOT NULL AND q."""+LIVE+
        " ORDER BY q.closes_at,q.request_id",(sid,stamp,stamp))
    waiting,editing=[],[]
    for row in rows:
        if not completed(menu.unpack(row),now):
            continue
        item=row["request_id"],row["closes_at"]
        if not row["feedback_id"]:
            waiting.append(item)
        elif row["answered_for"]==row["request_id"] and editable(row["created_at"],now):
            editing.append(item)
    return tuple(waiting),tuple(editing)


def pending(db,sid,now):
    return inbox(db,sid,now)[0]


def student_state(auth):
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        sid=auth._check(db,STUDENT)["student_id"]
        return inbox(db,sid,auth.clock())


def notifications(auth):
    return student_state(auth)[0]


def monitor(auth,rid=None):
    from modules.feedback import completed
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,ADMIN)
        now=auth.clock()
        stamp=instant(now)
        requests=db.execute("""SELECT q.*,m.meal_date,m.meal_type,m.food_items,m.serving_time,
            m.service_end_time,m.booking_deadline,m.finalized_at,m.is_cancelled
            FROM feedback_requests q JOIN menu m USING(menu_id)
            WHERE (? IS NULL OR q.request_id=?) ORDER BY q.request_id DESC""",(rid,rid))
        result=[]
        for row in requests:
            d=menu.unpack(row)
            d["status"]=state(row,stamp)
            d["answers"]=[dict(x) for x in db.execute("""SELECT rating,taste,quality,quantity,
                hygiene,category,comments FROM feedback WHERE request_id=? ORDER BY feedback_id DESC""",
                (row["request_id"],))]
            received=len(d["answers"])
            waiting=0
            if not d["is_cancelled"] and d["finalized_at"] and completed(d,now):
                waiting=db.execute("""SELECT count(*) FROM attendance a JOIN students s USING(student_id)
                    JOIN users u USING(user_id) WHERE a.menu_id=? AND a.attended=1
                    AND a.booking_status='Confirmed' AND u.is_active=1 AND u.role='student'
                    AND NOT EXISTS (SELECT 1 FROM feedback f WHERE f.menu_id=a.menu_id
                                    AND f.student_id=a.student_id)""",(d["menu_id"],)).fetchone()[0]
            eligible=received+waiting
            d.update(eligible=eligible,received=received,pending=waiting,
                     percent=100*received/eligible if eligible else None,
                     average=sum(x["rating"] for x in d["answers"])/received if received else None)
            result.append(d)
        return result

