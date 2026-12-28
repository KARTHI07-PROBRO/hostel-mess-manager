"""Session-scoped meal choices, roll calls and audited corrections."""
from datetime import date
from database.database import connection, transaction
from database import operations as op
from modules import menu
from modules.authentication import check_attempt
from modules.password_manager import Denied

ADMIN = "Meal Attendance"
SCHEDULE = "Meal schedule"
HISTORY = "Attendance history"
MARK = {None:"Pending", 1:"Present", 0:"Absent"}


def require(ok, message):
    if not ok:
        raise Denied(message)


def ratio(n,d):
    return n*100/d if d else None


def totals(confirmed, present, absent, cancelled=0, finalized=False, population=None):
    return dict(confirmed=confirmed,present=present,absent=absent,cancelled=cancelled,
                pending=confirmed-present-absent,percent=ratio(present,present+absent),
                no_show=ratio(absent,confirmed) if finalized else None,
                participation=ratio(confirmed,population))


def personal(auth, first, last, history=False, kind="", state="", upcoming=False):
    require(first<=last,"Check the date range.")
    t = menu.now(auth)
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        sid = auth._check(db,HISTORY if history else SCHEDULE)["student_id"]
        name = op.get_student(db,sid)["full_name"]
        cols = ",".join("m."+key for key in menu.PUBLIC.split(","))
        rows = db.execute(f"""SELECT {cols},m.finalized_at,m.attendance_version,
            a.booking_status,a.attended FROM menu m
            LEFT JOIN attendance a ON a.menu_id=m.menu_id AND a.student_id=?
            WHERE meal_date BETWEEN ? AND ? AND (?='' OR meal_type=?)
            AND (?=0 OR a.attendance_id IS NOT NULL)
            ORDER BY meal_date,CASE meal_type WHEN 'Breakfast' THEN 1 WHEN 'Lunch' THEN 2 ELSE 3 END""",
            (sid,str(first),str(last),kind,kind,int(history))).fetchall()
    meals = []
    for row in rows:
        d = menu.unpack(row)
        d["status"] = menu.status(d,t)
        booking = d["booking_status"] or "Not Booked"
        eligible = booking=="Confirmed" and not d["is_cancelled"]
        d["booking"] = booking
        d["attendance"] = MARK[d["attended"]] if eligible else "Not Applicable"
        d["final"] = ("Finalized" if d["finalized_at"] else
                      "Legacy" if not d["attendance_version"] and d["attended"] is not None else "Open")
        if upcoming and (not eligible or menu.bounds(d)[0]<=t):
            continue
        if state and state not in (booking,d["attendance"],d["status"]):
            continue
        meals.append(d)
    valid = [d for d in meals if d["attendance"]!="Not Applicable"]
    scored = [d for d in valid if d["final"]!="Open"]
    result = totals(len(valid),sum(d["attended"]==1 for d in scored),sum(d["attended"]==0 for d in scored))
    return name,meals,result


def signature(d):
    return tuple(d[k] for k in ("meal_date","meal_type","food_items","serving_time",
                                "service_end_time","booking_deadline","dietary_information","special_instructions"))


def book(auth, ids, cancel=False, expected=None):
    require(isinstance(ids,(list,tuple)) and ids and all(type(i) is int for i in ids)
            and len(ids)==len(set(ids)) and type(cancel) is bool,"Select distinct meals.")
    action = "Cancel booking" if cancel else "Confirm booking"
    with transaction(auth.path) as db:
        sid = auth._check(db,action)["student_id"]
        selected = []
        for mid in ids:
            d = menu._get(db,mid)
            if expected is not None:
                require(expected.get(mid)==signature(d),"Menu changed. Refresh and review your selection.")
            row = db.execute("SELECT booking_status,attended FROM attendance WHERE student_id=? AND menu_id=?",
                             (sid,mid)).fetchone()
            require(not d["finalized_at"] and menu.status(d,menu.now(auth))=="Booking Open",
                    "Booking is no longer open. Refresh and review your choices.")
            require(not row or row["attended"] is None,"Attendance already recorded.")
            require(bool(row and row["booking_status"]=="Confirmed")==cancel,
                    "Booking changed. Refresh and review your choices.")
            selected.append(d)
            if cancel:
                op.cancel_booking(db,sid,mid)
            elif row:
                op.reconfirm_booking(db,sid,mid)
            else:
                op.confirm_booking(db,sid,mid)
        auth._check(db,action)
        now = menu.now(auth)
        require(all(menu.status(d,now)=="Booking Open" for d in selected),
                "Deadline passed. No changes saved. Review your choices.")


def _summary(db, d):
    counts = db.execute("""SELECT count(*) FILTER(WHERE booking_status='Confirmed'),
        count(*) FILTER(WHERE attended=1),count(*) FILTER(WHERE attended=0),
        count(*) FILTER(WHERE booking_status='Cancelled') FROM attendance WHERE menu_id=?""",
        (d["menu_id"],)).fetchone()
    return totals(*counts,finalized=bool(d["finalized_at"]))


def roster(auth, day, kind, search="", department="", room="", booking="", mark="", page=0, size=10):
    require(type(page) is int and page>=0 and 1<=size<=100,"Invalid page.")
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,ADMIN)
        row = db.execute("SELECT * FROM menu WHERE meal_date=? AND meal_type=?",(str(day),kind)).fetchone()
        if not row:
            return None,totals(0,0,0),[],0
        meal = menu.unpack(row)
        meal["status"] = menu.status(meal,menu.now(auth))
        clause = """ FROM attendance a JOIN students s USING(student_id) JOIN users u USING(user_id)
                      WHERE a.menu_id=?"""
        args = [meal["menu_id"]]
        if search:
            clause += " AND instr(lower(s.full_name||' '||registration_number||' '||room_number),lower(?))"
            args.append(search.strip())
        for key,value in (("department",department),("room_number",room),("booking_status",booking)):
            if value:
                clause += " AND "+key+"=? COLLATE NOCASE"
                args.append(value)
        if mark:
            clause += """ AND CASE WHEN booking_status='Cancelled' THEN 'Not Applicable'
                WHEN attended=1 THEN 'Present' WHEN attended=0 THEN 'Absent' ELSE 'Pending' END=?"""
            args.append(mark)
        count = db.execute("SELECT count(*)"+clause,args).fetchone()[0]
        rows = db.execute("""SELECT attendance_id,booking_status,attended,s.student_id,
            registration_number,s.full_name,room_number,department,academic_year,is_active,
            (is_active OR eligible_at_service IS 1 OR datetime(booked_at,'localtime')<=datetime(?)) AS eligible"""+clause+
            " ORDER BY registration_number,s.student_id LIMIT ? OFFSET ?",(meal["booking_deadline"],*args,size,page*size))
        return meal,_summary(db,meal),[dict(r) for r in rows],count


def _check_meal(db,auth,mid,version,locked=False,ended=False):
    account = auth._check(db,ADMIN)
    d = menu._get(db,mid)
    require(d["attendance_version"]==version,"Another administrator saved changes. Refresh first.")
    require(bool(d["finalized_at"])==locked,"Check the finalization status and refresh.")
    state = menu.status(d,menu.now(auth))
    require(state=="Completed" or (not ended and state=="In Service"),
            "Select a completed service." if ended else "Service has not started or was cancelled.")
    return d,account


def save(auth,mid,version,changes,remaining=False):
    """Changes map attendance IDs to (original, new). All writes are atomic."""
    require(changes,"No changes to save.")
    with transaction(auth.path) as db:
        meal,_ = _check_meal(db,auth,mid,version,ended=remaining)
        for aid,(old,new) in changes.items():
            require(type(aid) is int and (new is None or type(new) is int and new in (0,1))
                    and old!=new,"Invalid attendance change.")
            if remaining:
                require(old is None and new==0,"Only pending students can be marked absent.")
            changed = db.execute("""UPDATE attendance SET attended=?,updated_at=CURRENT_TIMESTAMP
                WHERE attendance_id=? AND menu_id=? AND booking_status='Confirmed' AND attended IS ?
                AND EXISTS (SELECT 1 FROM students s JOIN users USING(user_id)
                                  WHERE s.student_id=attendance.student_id AND role='student'
                                  AND (is_active=1 OR eligible_at_service IS 1
                                       OR datetime(attendance.booked_at,'localtime')<=datetime(?)))""",
                                 (new,aid,mid,old,meal["booking_deadline"]))
            require(changed.rowcount==1,"Student inactive, ineligible or changed. Review the roll.")
        db.execute("UPDATE menu SET attendance_version=attendance_version+1 WHERE menu_id=?",(mid,))


def finalize(auth,mid,version,review,confirmed=False):
    require(confirmed is True,"Confirm finalization.")
    with transaction(auth.path) as db:
        d,user = _check_meal(db,auth,mid,version,ended=True)
        stats = _summary(db,d)
        require(stats==review,"Counts changed. Review attendance again.")
        require(stats["confirmed"] and not stats["pending"],"Resolve all eligible bookings first.")
        db.execute("""UPDATE menu SET finalized_at=CURRENT_TIMESTAMP,finalized_by=?,
                      attendance_version=attendance_version+1 WHERE menu_id=?""",(user["user_id"],mid))


def correct(auth,mid,version,aid,old,new,reason,password):
    require(isinstance(reason,str) and 1<=len(reason.strip())<=500,"Enter a correction reason.")
    require(type(new) is int and new in (0,1) and old in (0,1) and new!=old,"Choose a different mark.")
    with transaction(auth.path) as db:
        _,user = _check_meal(db,auth,mid,version,locked=True,ended=True)
        require(db.execute("""SELECT 1 FROM attendance WHERE attendance_id=? AND menu_id=?
                   AND attended=? AND booking_status='Confirmed'""",(aid,mid,old)).fetchone(),
                "Attendance changed. Refresh first.")
        valid = check_attempt(db,user,password,auth.clock())
        if valid:
            auth._check(db,ADMIN)
            db.execute("""INSERT INTO attendance_corrections
                       (attendance_id,administrator,previous,replacement,reason) VALUES(?,?,?,?,?)""",
                       (aid,user["user_id"],old,new,reason.strip()))
    require(valid,"Administrator verification failed. Check your password or try later.")


def history_counts(auth,first,last,kind=""):
    """Per-service inputs for future planning. Never infer past enrollment."""
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,ADMIN)
        today = menu.now(auth)
        population = op.count_active_students(db)
        result = []
        for row in db.execute("""SELECT * FROM menu WHERE is_cancelled=0 AND meal_date BETWEEN ? AND ?
                AND (?='' OR meal_type=?) ORDER BY meal_date,menu_id""",(str(first),str(last),kind,kind)):
            meal = menu.unpack(row)
            stats = _summary(db,meal)
            if menu.bounds(meal)[0]>today:
                stats["participation"] = ratio(stats["confirmed"],population)
            result.append(dict(stats,date=meal["meal_date"],kind=meal["meal_type"],finalized=bool(meal["finalized_at"])))
        return result


def finalized_history(auth,first,last,kind=""):
    records = [r for r in history_counts(auth,first,last,kind) if r["finalized"]]
    return records,ratio(sum(r["absent"] for r in records),sum(r["confirmed"] for r in records))


def stage(changes,row,value):
    aid = row["attendance_id"]
    if row["attended"]==value:
        changes.pop(aid,None)
    else:
        changes[aid] = (row["attended"],value)

