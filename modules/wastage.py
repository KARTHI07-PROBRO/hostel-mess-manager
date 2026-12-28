"""Waste measurements. Quantities are whole grams and money is in paise internally."""
from calendar import monthrange
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
import json

import config
from database.database import connection, transaction
from modules import estimation as e, menu
from modules.password_manager import Denied

PAGE = "Wastage Tracker"
REASONS = ("Excess food preparation", "Unexpected student absence", "Low food preference",
           "Taste or quality issues", "Excessive serving portions", "Menu change",
           "Food spoilage", "Preparation error", "Special event cancellation",
           "Unexpected hostel closure", "Other", "Unknown")
PARTS = ("unserved_g", "plate_g", "other_g")
SORT = {"Date":"m.meal_date", "Meal":"m.meal_type", "Waste":"w.wasted_kg",
        "Loss":"round(w.wasted_kg*w.basis_paise)", "Prepared":"p.prepared_kg"}
LEVELS = ("Low", "Moderate", "High", "Unrecorded", "N/A")


def classify(percent):
    if percent is None:
        return "N/A"
    if percent < config.WASTE_LOW:
        return "Low"
    return "Moderate" if percent <= config.WASTE_HIGH else "High"


def quantity(total, unit, parts=None):
    if unit not in ("kg","g"):
        raise Denied("Choose kg or g.")
    def grams(value):
        n = 1000 if unit=="kg" else 1
        return int(e.number(value,"waste",1000000000//n,3 if n==1000 else 0)*n)
    if parts is None:
        return grams(total), (None,)*3
    if total not in ("",None) or not isinstance(parts,(list,tuple)) or len(parts)!=3:
        raise Denied("Use either a total or three components.")
    values = tuple(map(grams,parts))
    if sum(values)>1000000000:
        raise Denied("Combined waste exceeds 1,000,000 kg.")
    return sum(values), values


def calculate(prepared, wasted, rate, attendees=None):
    if wasted is None:
        return dict(percent=None,loss=None,remaining=None,per=None,severity="Unrecorded")
    if prepared is None or not 0<=wasted<=prepared:
        raise Denied("Waste must be between zero and the actual prepared quantity.")
    percent = D(wasted)*100/prepared if prepared else None
    return dict(percent=percent,loss=e.cost(D(wasted)/1000,rate) if rate is not None else None,
                remaining=prepared-wasted,per=D(wasted)/attendees if attendees else None,
                severity=classify(percent))


def summary(rows):
    done = [r for r in rows if r["wasted"] is not None]
    prepared = [r["prepared"] for r in rows if r["prepared"] is not None]
    grams = sum(r["wasted"] for r in done) if done else None
    base = sum(r["prepared"] for r in done)
    attendees = sum(r["actual"] for r in done) if all(r.get("actual") is not None for r in done) else None
    values = calculate(base,grams,None,attendees)
    amounts = [calculate(r["prepared"],r["wasted"],r["rate"])["loss"] for r in done]
    values.update(loss=sum(amounts) if amounts and None not in amounts else None,
                  measured=len(done),pending=len(prepared)-len(done),base=base,
                  prepared=sum(prepared) if prepared else None,wasted=grams)
    return values


def periods(today):
    monday = menu.monday(today)
    month = today.replace(day=1)
    prev = month-timedelta(days=1)
    yesterday = today-timedelta(days=1)
    return {"Today":(today,today),"Yesterday":(yesterday,yesterday),
            "This week":(monday,monday+timedelta(days=6)),
            "Previous week":(monday-timedelta(days=7),monday-timedelta(days=1)),
            "This month":(month,month.replace(day=monthrange(today.year,today.month)[1])),
            "Previous month":(prev.replace(day=1),prev)}


QUERY = """
SELECT p.preparation_id,p.revision prep_revision,p.cost_per_kg_paise,p.recommended_kg,
       CAST(round(p.prepared_kg*1000) AS INTEGER) prepared,
       m.menu_id,m.meal_date,m.meal_type,m.food_items,m.serving_time,m.service_end_time,
       m.is_cancelled,m.finalized_at,w.waste_id,w.revision,w.reason,w.notes,w.recorder,
       w.unserved_g,w.plate_g,w.other_g,w.updated_at,w.measured_at,w.recorded_at,
       u.username,CAST(round(w.wasted_kg*1000) AS INTEGER) wasted,
       CASE WHEN w.waste_id IS NULL THEN p.cost_per_kg_paise ELSE w.basis_paise END rate,
       (SELECT count(*) FROM attendance a WHERE a.menu_id=m.menu_id
        AND a.booking_status='Confirmed') confirmed,
       CASE WHEN m.finalized_at IS NOT NULL AND m.is_cancelled=0 THEN
        (SELECT count(*) FROM attendance a WHERE a.menu_id=m.menu_id
         AND a.booking_status='Confirmed' AND a.attended=1) END actual
FROM menu m JOIN food_preparation p USING(menu_id)
LEFT JOIN food_wastage w USING(preparation_id) LEFT JOIN users u ON u.user_id=w.recorder
"""


def _row(row):
    if not row:
        raise Denied("Select a valid meal with recorded preparation.")
    d = dict(row)
    defaults = menu.defaults(d["meal_date"],d["meal_type"])
    for key in ("serving_time","service_end_time"):
        d[key] = d[key] or defaults[key]
    d.update(calculate(d["prepared"],d["wasted"],d["rate"],d["actual"]))
    d["food"] = " • ".join(menu.items(d["food_items"]))
    return d


def _get(db,pid):
    return _row(db.execute(QUERY+" WHERE p.preparation_id=?",(pid,)).fetchone())


def detail(auth,pid):
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,PAGE)
        row = _get(db,pid)
        trail = db.execute("""SELECT c.*,u.username FROM waste_corrections c
            JOIN users u ON u.user_id=c.corrected_by WHERE waste_id=? ORDER BY revision DESC""",
            (row["waste_id"],)).fetchall()
        return row, [dict(r) for r in trail]


def describe(rows):
    top = max((r for r in rows if r["percent"] is not None),key=lambda r:r["percent"],default=None)
    reasons = Counter(r["reason"] or "Unknown" for r in rows if r["waste_id"])
    return dict(summary(rows),top=top,common=reasons.most_common(1)[0][0] if reasons else None)


def recommendations(rows):
    tips = []
    missing = sum(r["wasted"] is None for r in rows)
    if missing:
        tips.append(f"{missing} pending. Complete measurements before drawing conclusions.")
    for kind in menu.KINDS:
        sample = [r for r in rows if r["meal_type"]==kind and r["waste_id"]]
        high = [r for r in sample if r["severity"]=="High"]
        if high:
            tips.append(f"{kind} exceeded {config.WASTE_HIGH}% on {len(high)} date(s), including "
                        f"{high[0]['meal_date']}. Review preparation quantity and attendance.")
        for predicate,label,advice in (
            (lambda r:r["actual"] is not None and r["actual"]<r["confirmed"],
             "attendance below bookings","Check booking accuracy and no-shows."),
            (lambda r:bool(r["plate_g"]),"plate waste recorded","Review portions and seek feedback."),
            (lambda r:r["reason"]==REASONS[3],"quality concerns reported","Review menu feedback and food quality.")):
            hits = [r for r in sample if predicate(r)]
            if len(hits)>=3 and len(hits)*2>len(sample):
                tips.append(f"{kind} · {len(hits)} of {len(sample)} with {label} "
                            f"(including {hits[0]['meal_date']}). {advice}")
    return tips


def report(auth,first,last,kind=None,level=None,reason=None,search="",sort="Date",desc=True,page=1,size=6):
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,PAGE)
        if (first>last or sort not in SORT or kind and kind not in menu.KINDS
                or level and level not in LEVELS or not 1<=size<=100 or page<1):
            raise Denied("Check report filters and dates.")
        where = " WHERE m.meal_date BETWEEN ? AND ?"
        args = [str(first),str(last)]
        if kind:
            where += " AND m.meal_type=?"
            args.append(kind)
        if reason:
            where += " AND w.waste_id IS NOT NULL AND coalesce(w.reason,'Unknown')=?"
            args.append(reason)
        order = SORT[sort]+(" DESC" if desc else " ASC")+",p.preparation_id"
        rows = [_row(r) for r in db.execute(QUERY+where+" ORDER BY "+order,args)]
    if level:
        rows = [r for r in rows if r["severity"]==level]
    if search.strip():
        keys = ("meal_date","meal_type","food","reason","notes","username")
        rows = [r for r in rows if search.strip().casefold() in
                " ".join(r[k] or "" for k in keys).casefold()]
    start = (page-1)*size
    return dict(describe(rows),rows=rows[start:start+size],count=len(rows),
                tips=recommendations(rows),groups={
                    key:{label:summary([r for r in rows if r[key]==label])
                         for label in dict.fromkeys(r[key] for r in rows)}
                    for key in ("meal_type","reason")})


def preview(row,total=None,unit="kg",parts=None,reason="Unknown",notes="",correction="",
            measured_at="",exception=False,now=None):
    grams,components = quantity(total,unit,parts)
    values = calculate(row["prepared"],grams,row["rate"],row["actual"])
    if reason not in REASONS or any(not isinstance(v,str) or len(v)>500 for v in (notes,correction)):
        raise Denied("Select a reason and limit each note to 500 characters.")
    if reason=="Other" and not notes.strip():
        raise Denied("Explain Other in remarks.")
    if row["waste_id"] and not correction.strip():
        raise Denied("Enter a correction reason.")
    if row["is_cancelled"]:
        if exception is not True or not notes.strip():
            raise Denied("Confirm cancelled service and document the discard.")
    if not row["waste_id"]:
        try:
            stamp = datetime.fromisoformat(measured_at)
        except (TypeError,ValueError):
            raise Denied("Use local YYYY-MM-DD HH:MM for the measurement.")
        if stamp.tzinfo or not now or stamp>now or stamp.date().isoformat()<row["meal_date"]:
            raise Denied("Check the meal date and measurement time.")
        if not row["is_cancelled"] and stamp<menu.bounds(row)[1]:
            raise Denied("Measure after service ends.")
    return dict(values,wasted=grams,components=components,reason=reason,notes=notes.strip())


def save(auth,reviewed,confirm=False,**inputs):
    with transaction(auth.path) as db:
        uid = auth._check(db,PAGE)["user_id"]
        row = _get(db,reviewed.get("preparation_id"))
        if row!=reviewed:
            raise Denied("Measurement or preparation changed. Reload before saving.")
        if confirm is not True:
            raise Denied("Confirm the measurement first.")
        result = preview(row,now=menu.now(auth),**inputs)
        stamp = auth.clock().astimezone().isoformat(timespec="seconds")
        changes = (result["wasted"]/1000,*result["components"],result["reason"],result["notes"],stamp)
        pid = row["preparation_id"]
        if row["waste_id"] is None:
            db.execute("""INSERT INTO food_wastage(wasted_kg,unserved_g,plate_g,other_g,reason,
                notes,updated_at,preparation_id,recorder,measured_at,recorded_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(*changes,pid,uid,inputs["measured_at"],stamp))
        else:
            db.execute("""UPDATE food_wastage SET wasted_kg=?,unserved_g=?,plate_g=?,other_g=?,
                reason=?,notes=?,updated_at=?,revision=revision+1 WHERE preparation_id=?""",(*changes,pid))
            def snapshot(data):
                return json.dumps({k:data[k] for k in ("wasted",*PARTS,"reason","notes","prepared",
                    "rate","measured_at","updated_at","recorder","revision")},ensure_ascii=False)
            db.execute("INSERT INTO waste_corrections VALUES(?,?,?,?,?,?,?)",
                (row["waste_id"],row["revision"]+1,snapshot(row),snapshot(_get(db,pid)),
                 inputs["correction"].strip(),uid,stamp))
        auth._check(db,PAGE)
        return _get(db,pid)

