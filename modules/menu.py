"""Authorized local meal schedules. Clock values in forms are local wall time."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import config
from database.database import connection, transaction
from modules.password_manager import Denied

KINDS = tuple(config.MEAL_DEFAULTS)
DAY = timedelta(days=1)
PUBLIC = "menu_id,meal_date,meal_type,food_items,booking_deadline,serving_time,service_end_time,special_instructions,dietary_information,is_cancelled"
STATUSES = ("Not Scheduled","Upcoming","Booking Open","Booking Closed","In Service","Completed","Cancelled")


def now(auth):
    return auth.clock().astimezone().replace(tzinfo=None)


def monday(day):
    return day - DAY*day.weekday()


def defaults(day, kind):
    start, deadline, grams = config.MEAL_DEFAULTS[kind]
    end = datetime.fromisoformat(f"{day}T{start}") + timedelta(minutes=config.SERVICE_MINUTES)
    return dict(meal_date=str(day),meal_type=kind,serving_time=start,service_end_time=end.strftime("%H:%M"),
                booking_deadline=f"{day} {deadline}",grams=grams,buffer_percentage=config.BUFFER,
                food_items=[],special_instructions="",dietary_information="",admin_notes="")


def items(raw):
    if raw.startswith("items:v1:"):
        try:
            values = json.loads(raw[9:])
            if isinstance(values,list) and all(isinstance(x,str) for x in values):
                return values
        except ValueError:
            pass
    return [raw]


def local(value):
    stamp = datetime.fromisoformat(value)
    return stamp.astimezone().replace(tzinfo=None) if stamp.tzinfo else stamp


def unpack(row):
    d = dict(row)
    for key,value in defaults(d["meal_date"], d["meal_type"]).items():
        if key in d and d[key] is None:
            d[key] = value
    d["food_items"] = items(d["food_items"])
    d["booking_deadline"] = local(d["booking_deadline"]).isoformat(" ",timespec="minutes")
    if "serving_size_kg" in d:
        d["grams"] = Decimal(str(d["serving_size_kg"]))*1000
    return d


def bounds(d):
    start,end = [datetime.fromisoformat(d["meal_date"]+"T"+d[k]) for k in ("serving_time","service_end_time")]
    return start, end + DAY if end < start else end


def status(d,t):
    if not d:
        return STATUSES[0]
    if d.get("is_cancelled"):
        return "Cancelled"
    start,end = bounds(d)
    deadline = local(d["booking_deadline"])
    if t >= end:
        return "Completed"
    if t >= start:
        return "In Service"
    if t >= deadline:
        return "Booking Closed"
    return "Upcoming" if deadline-t > timedelta(hours=config.OPEN_HOURS) else "Booking Open"


class Invalid(Denied):
    def __init__(self,key,message):
        self.errors = {key:message}
        super().__init__(message)


def validate(d,t):
    for k,fmt in (("meal_date","%Y-%m-%d"),("serving_time","%H:%M"),("service_end_time","%H:%M"),
                  ("booking_deadline","%Y-%m-%d %H:%M")):
        try:
            if datetime.strptime(d[k],fmt).strftime(fmt)!=d[k]:
                raise ValueError
        except (KeyError,TypeError,ValueError):
            raise Invalid(k,"Check the date or time format.")
    if d.get("meal_type") not in KINDS:
        raise Invalid("meal_type","Select a meal type.")
    if not 2<=date.fromisoformat(d["meal_date"]).year<=9998:
        raise Invalid("meal_date","Use a year between 0002 and 9998.")
    start,end = bounds(d)
    if start <= t:
        raise Invalid("meal_date","Choose a future serving time.")
    if start==end or end-start>timedelta(hours=12):
        raise Invalid("service_end_time","Service must last 1 minute to 12 hours.")
    if local(d["booking_deadline"]) >= start:
        raise Invalid("booking_deadline","Deadline must precede service.")
    foods = d.get("food_items")
    if not isinstance(foods,list) or not 1<=len(foods)<=50 or any(not isinstance(x,str) or not 1<=len(x.strip())<=200 for x in foods):
        raise Invalid("food_items","Enter 1–50 items, each 1–200 characters.")
    foods = [x.strip() for x in foods]
    if len(set(x.casefold() for x in foods))!=len(foods):
        raise Invalid("food_items","Remove duplicate items.")
    numbers = []
    for key,lo,hi in (("grams",1,1000000),("buffer_percentage",0,100)):
        try:
            v = Decimal(str(d[key]))
            if not v.is_finite() or not lo<=v<=hi:
                raise ValueError
        except (InvalidOperation,KeyError,ValueError):
            raise Invalid(key,f"Enter a number from {lo} to {hi}.")
        numbers.append(float(v/1000 if key=="grams" else v))
    result = {k:d[k] for k in ("meal_date","meal_type","serving_time","service_end_time","booking_deadline")}
    for k in ("special_instructions","dietary_information","admin_notes"):
        if not isinstance(d.get(k,""),str):
            raise Invalid(k,"Enter text.")
        value = d.get(k,"").strip()
        if len(value)>500:
            raise Invalid(k,"Use at most 500 characters.")
        result[k] = value
    return dict(result,food_items="items:v1:"+json.dumps(foods,ensure_ascii=False),
                serving_size_kg=numbers[0],buffer_percentage=numbers[1])


def _get(db,mid):
    row = db.execute("SELECT * FROM menu WHERE menu_id=?", (mid,)).fetchone()
    if not row:
        raise Denied("Meal no longer exists.")
    return unpack(row)


def _links(db,mid):
    return any(db.execute(f"SELECT 1 FROM {table} WHERE menu_id=? LIMIT 1",(mid,)).fetchone()
               for table in ("attendance","food_preparation","feedback","predictions","feedback_requests"))


def _protect(db,d,t):
    mid = d["menu_id"]
    if bounds(d)[0]<=t or db.execute("""SELECT 1 FROM food_preparation WHERE menu_id=?
        UNION ALL SELECT 1 FROM attendance WHERE menu_id=? AND attended IS NOT NULL
        UNION ALL SELECT 1 FROM feedback WHERE menu_id=?""",(mid,mid,mid)).fetchone():
        raise Denied("Started or recorded meals are protected.")


def _write(db,d,t,mid=None):
    values = validate(d,t)
    slot = (d["meal_date"],d["meal_type"])
    if db.execute("SELECT 1 FROM menu WHERE meal_date=? AND meal_type=? AND menu_id IS NOT ?",(*slot,mid)).fetchone():
        raise Invalid("meal_type","This slot already has a meal.")
    if mid is not None:
        old = _get(db,mid)
        _protect(db,old,t)
        if old["is_cancelled"] or (slot!=(old["meal_date"],old["meal_type"]) and _links(db,mid)):
            raise Denied("Restore first or keep the original linked slot.")
        if values["booking_deadline"] != old["booking_deadline"]:
            values.update(cutoff_count=None,cutoff_tracked=int(local(values["booking_deadline"])>t))
        assignments = ",".join(k+"=?" for k in values)
        db.execute(f"UPDATE menu SET {assignments},updated_at=CURRENT_TIMESTAMP WHERE menu_id=?",(*values.values(),mid))
        return mid
    values["cutoff_tracked"] = int(local(values["booking_deadline"])>t)
    cols = ",".join(values)
    marks = ",".join("?" for _ in values)
    return db.execute(f"INSERT INTO menu({cols},updated_at) VALUES({marks},CURRENT_TIMESTAMP)",tuple(values.values())).lastrowid


def save(auth,d,mid=None):
    with transaction(auth.path) as db:
        auth._check(db,"Food Menu")
        return _write(db,d,now(auth),mid)


def change(auth,mid,action,reason="",confirmed=False):
    with transaction(auth.path) as db:
        auth._check(db,"Food Menu")
        if not confirmed:
            raise Denied("Confirm this operation.")
        d = _get(db,mid)
        t = now(auth)
        _protect(db,d,t)
        if action=="Cancel" and not d["is_cancelled"]:
            if not 1<=len(reason.strip())<=500:
                raise Denied("Enter a cancellation reason (1–500 characters).")
            db.execute("""UPDATE menu SET is_cancelled=1,cancellation_reason=?,cancelled_at=CURRENT_TIMESTAMP,
                updated_at=CURRENT_TIMESTAMP WHERE menu_id=?""",(reason.strip(),mid))
            db.execute("""UPDATE attendance SET booking_status='Cancelled',updated_at=CURRENT_TIMESTAMP
                WHERE menu_id=? AND attended IS NULL""",(mid,))
        elif action=="Restore" and d["is_cancelled"]:
            if not t<local(d["booking_deadline"])<bounds(d)[0]:
                raise Denied("Restoration requires a valid future deadline.")
            db.execute("UPDATE menu SET is_cancelled=0,cutoff_count=NULL,cutoff_tracked=1,updated_at=CURRENT_TIMESTAMP WHERE menu_id=?",(mid,))
        elif action=="Delete" and not _links(db,mid) and not d["is_cancelled"]:
            db.execute("DELETE FROM menu WHERE menu_id=?",(mid,))
        else:
            raise Denied("This meal cannot be changed that way.")


def read(auth,first,last,kind="",state="",search="",student=False):
    if first>last:
        raise Denied("Start date must precede end date.")
    t = now(auth)
    week = monday(t.date())
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,"Today's menu" if student else "Food Menu")
        cols = PUBLIC if student else "*"
        rows = db.execute(f"SELECT {cols} FROM menu WHERE meal_date BETWEEN ? AND ?",(str(first),str(last)))
        meals = [unpack(r) for r in rows]
        stats = None
        if not student:
            counts = db.execute("""SELECT count(CASE WHEN meal_date=? AND is_cancelled=0 THEN 1 END),
                count(CASE WHEN meal_date BETWEEN ? AND ? AND is_cancelled=0 THEN 1 END),
                count(CASE WHEN is_cancelled=0 AND (meal_date>? OR (meal_date=? AND
                coalesce(serving_time,CASE meal_type WHEN 'Breakfast' THEN ? WHEN 'Lunch' THEN ? ELSE ? END)>?)) THEN 1 END),
                count(CASE WHEN meal_date BETWEEN ? AND ? THEN 1 END) FROM menu""",
                (str(t.date()),str(week),str(week+6*DAY),str(t.date()),str(t.date()),*(config.MEAL_DEFAULTS[k][0] for k in ("Breakfast","Lunch","Dinner")),t.strftime("%H:%M"),str(week),str(week+6*DAY))).fetchone()
            stats = (*counts[:3],7*len(KINDS)-counts[3])
    result = {}
    for d in meals:
        d["status"] = status(d,t)
        haystack = " ".join([d["meal_date"],d["meal_type"],*d["food_items"]])
        if (not kind or kind==d["meal_type"]) and (not state or state==d["status"]) and search.strip().casefold() in haystack.casefold():
            result[d["meal_date"],d["meal_type"]] = d
    return result,stats


def copy_menu(auth,source,target,scope="Day",kind="",policy="Preview",expected=None):
    if scope=="Week":
        source,target = monday(source),monday(target)
    if scope not in ("Day","Week","Meal") or source==target:
        raise Denied("Choose different source and destination periods.")
    with transaction(auth.path) as db:
        auth._check(db,"Food Menu")
        t = now(auth)
        rows = db.execute("""SELECT * FROM menu WHERE meal_date BETWEEN ? AND ?
            AND (?!='Meal' OR meal_type=?) ORDER BY meal_date,menu_id""",
            (str(source),str(source+6*DAY if scope=="Week" else source),scope,kind)).fetchall()
        plan = []
        for row in rows:
            d = unpack(row)
            delta = target-source
            d["meal_date"] = str(date.fromisoformat(d["meal_date"])+delta)
            d["booking_deadline"] = (local(d["booking_deadline"])+delta).isoformat(" ",timespec="minutes")
            match = db.execute("SELECT * FROM menu WHERE meal_date=? AND meal_type=?",
                               (d["meal_date"],d["meal_type"])).fetchone()
            mode = "Protected" if bounds(d)[0]<=t else "New"
            if mode=="New":
                validate(d,t)
            if match and mode=="New":
                old = unpack(match)
                mode = "Protected" if old["is_cancelled"] or _links(db,match["menu_id"]) or bounds(old)[0]<=t else "Replaceable"
            plan.append((mode,d,dict(match) if match else None))
        if not plan:
            raise Denied("No source meals found.")
        if policy=="Preview":
            return plan
        if policy not in ("Skip","Replace") or plan!=expected:
            raise Denied("Review the current copy preview first.")
        copied = 0
        for mode,d,match in plan:
            if mode=="New" or mode=="Replaceable" and policy=="Replace":
                _write(db,d,t,match["menu_id"] if match else None)
                copied += 1
        return copied
