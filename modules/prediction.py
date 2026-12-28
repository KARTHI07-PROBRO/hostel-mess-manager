"""Advisory forecasts for administrators. No estimate or attendance writes."""
from datetime import datetime,date
from database.database import connection,transaction
from database.operations import count_active_students
from modules import estimation,menu,model_evaluation as models
from modules.password_manager import Denied

PAGE="Smart Prediction"
METHODS=models.METHODS
ML_MESSAGE="Insufficient historical data for ML prediction."

ROLLS="""
SELECT m.*,count(a.attendance_id) booked,count(a.attended) marked,sum(a.attended) actual,
       max(datetime(a.booked_at,'localtime')) last_booking,
       count(datetime(a.booked_at)) valid_dates,
       datetime(m.finalized_at,'localtime') finished,
       max(datetime(c.changed,'localtime')) corrected
FROM menu m
JOIN attendance a ON a.menu_id=m.menu_id AND a.booking_status='Confirmed'
LEFT JOIN (SELECT attendance_id,max(corrected_at) changed FROM attendance_corrections
           GROUP BY attendance_id) c USING(attendance_id)
WHERE m.meal_type=? AND m.meal_date<? AND m.is_cancelled=0 AND m.finalized_at IS NOT NULL
GROUP BY m.menu_id ORDER BY m.meal_date"""


def observations(db,kind,day,asof):
    result=[]
    for row in db.execute(ROLLS,(kind,str(day))):
        if (not row["cutoff_tracked"] or row["booked"]!=row["marked"]
            or row["valid_dates"]!=row["booked"] or row["cutoff_count"] not in (None,row["booked"])):
            continue
        try:
            d=menu.unpack(row)
            deadline=menu.local(d["booking_deadline"])
            start,end=menu.bounds(d)
            ready=max(end,menu.local(row["finished"]),menu.local(row["corrected"] or row["finished"]))
            if (ready>=asof or menu.local(row["finished"])<start or deadline>=start or menu.local(row["last_booking"])>deadline
                or result and deadline<=result[-1].cutoff):
                continue
            result.append(models.Observation(row["meal_date"],deadline,ready,row["booked"],row["actual"]))
        except (ValueError,TypeError,OverflowError):
            continue
    return result


def snapshots(db,first="0001-01-01",last="9999-12-31",kind="All Meals"):
    rows=db.execute("""SELECT p.*,m.is_cancelled,m.finalized_at,
         count(a.attendance_id) total,count(a.attended) marked,sum(a.attended) actual
         FROM predictions p JOIN menu m USING(menu_id)
         LEFT JOIN attendance a ON a.menu_id=p.menu_id AND a.booking_status='Confirmed'
         WHERE p.day BETWEEN ? AND ? AND (?='All Meals' OR p.kind=?)
         GROUP BY p.prediction_id ORDER BY p.prediction_id DESC""",(str(first),str(last),kind,kind))
    seen=set()
    history=[]
    for row in rows:
        d=dict(row)
        if d["is_cancelled"] or not d["finalized_at"] or d["total"]!=d["marked"]:
            d["actual"]=None
        elif not d["total"]:
            d["actual"]=0
        key=d["menu_id"],d["method"],d["phase"]
        d["latest"]=key not in seen
        seen.add(key)
        d["error"]=None if d["actual"] is None else d["predicted"]-d["actual"]
        history.append(d)
    return history


def performance(history):
    groups={}
    for d in history:
        if d["latest"] and d["error"] is not None:
            groups.setdefault((d["kind"],d["method"],d["phase"]),[]).append(d["error"])
    return {key:models.metrics(values) for key,values in groups.items()}


def quantity(count,grams,buffer):
    return estimation.calculate(count,grams,buffer)["target"]


def dashboard(auth,day,kind,window=7,method=METHODS[3],save=False):
    if kind not in menu.KINDS or method not in METHODS or window not in models.WINDOWS:
        raise Denied("Choose a valid method, window and meal.")
    try:
        day=date.fromisoformat(str(day))
        if not 2<=day.year<=9998:
            raise ValueError
    except ValueError:
        raise Denied("Enter a date as YYYY-MM-DD.")
    with (transaction(auth.path) if save else connection(auth.path,"ro")) as db:
        if not save:
            db.execute("BEGIN")
        auth._check(db,PAGE)
        now=menu.now(auth)
        row=db.execute("SELECT * FROM menu WHERE meal_date=? AND meal_type=? AND is_cancelled=0",
                       (str(day),kind)).fetchone()
        meal=menu.unpack(row) if row else None
        valid=meal and menu.bounds(meal)[0]>now and not meal["finalized_at"]
        deadline=menu.local(meal["booking_deadline"]) if valid else now
        asof=min(now,deadline)
        rows=observations(db,kind,day,asof)
        examples,trials,scores=models.evaluate(rows,window)
        result=dict(day=str(day),kind=kind,window=window,method=method,trials=trials,scores=scores,
                    history=snapshots(db,kind=kind),count=len(rows),past=[],forecast=None,
                    notice="Select an upcoming scheduled meal.",meal=meal,phase="",saved=False)
        if not valid:
            return result
        slot=estimation._slot(db,meal,now,count_active_students(db))
        values=slot["values"]
        count,grams,buffer=values["count"],values["grams"],values["buffer"]
        predictions,past,train=models.forecasts(rows,examples,str(day),asof,count,window)
        if METHODS[4] not in scores:
            predictions.pop(METHODS[4],None)
        phase="Preliminary" if now<deadline else "Cutoff"
        forecast=predictions.get(method)
        amounts={name:quantity(v,grams,buffer) for name,v in predictions.items()}
        notice="Advisory only. Review the confirmed requirement before preparing food."
        if forecast is None:
            notice=ML_MESSAGE if method==METHODS[4] else "Insufficient comparable finalized meals."
        result.update(past=past,train=train,values=values,phase=phase,source=slot["source"],
                      rate=models.no_show(past),forecast=forecast,predictions=predictions,
                      amounts=amounts,notice=notice,asof=asof)
        if save and forecast is not None:
            auth._check(db,PAGE)
            end=menu.now(auth)
            if end>=menu.bounds(meal)[0] or (now<deadline<=end):
                raise Denied("Service or cutoff changed. Refresh before generating.")
            samples=train if method==METHODS[4] else 0 if method==METHODS[0] else len(past)
            db.execute("""INSERT INTO predictions(menu_id,day,kind,method,stamp,cutoff,phase,
                samples,bookings,predicted,kg,grams,buffer,model) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (meal["menu_id"],str(day),kind,method,auth.clock().isoformat(),asof.isoformat(),
                 phase,samples,count,forecast,float(amounts[method]),float(grams),float(buffer),
                 f"v1 / {window} meals / {slot['source']}"))
            result.update(saved=True,history=snapshots(db,kind=kind))
        return result


def compact(db,now):
    history=snapshots(db)
    upcoming=next((d for d in sorted(history,key=lambda d:d["day"])
        if not d["is_cancelled"] and not d["finalized_at"] and d["day"]>=str(now.date())
        and menu.bounds(menu._get(db,d["menu_id"]))[0]>now),None)
    errors=[d["error"] for d in history if d["latest"] and d["error"] is not None]
    return upcoming,models.metrics(errors)



def history(auth):
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,PAGE)
        return snapshots(db)
