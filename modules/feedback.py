"""Session-bound meal reviews and aggregate reporting."""
from collections import Counter,defaultdict
from datetime import date,datetime,timezone,timedelta
from statistics import mean
import config
from database.database import connection,transaction
from modules import menu, feedback_requests as requests
from modules.password_manager import Denied

ADMIN="Feedback"
SELF="Food feedback"
CATEGORIES=("Excellent food","Taste improvement","Food quality","Serving quantity",
            "Menu variety","Hygiene concern","Service timing","Other")
FIELDS=("rating","taste","quality","quantity","hygiene")
LABELS=("Overall","Taste","Food quality","Serving quantity","Hygiene")
ALL=("0001-01-01","9999-12-31","All Meals","All ratings","All categories","")
BASE=""" FROM attendance a JOIN menu m USING(menu_id)
 LEFT JOIN feedback f ON f.menu_id=m.menu_id AND f.student_id=a.student_id
 WHERE a.booking_status='Confirmed' AND a.attended=1 AND m.finalized_at IS NOT NULL
 AND m.is_cancelled=0"""
MEAL="m.booking_deadline,m.menu_id,m.meal_date,m.meal_type,m.food_items,m.serving_time,m.service_end_time,m.finalized_at"
REVIEW="f.request_id,f.feedback_id,f.rating,f.taste,f.quality,f.quantity,f.hygiene,f.category,f.created_at,f.updated_at"


def utc(value):
    t=datetime.fromisoformat(value)
    return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)


def editable(created,now):
    return bool(created and timedelta(0)<=now-utc(created)<timedelta(hours=config.FEEDBACK_HOURS))


def completed(d,now):
    return menu.bounds(d)[1]<=now.astimezone().replace(tzinfo=None) and utc(d["finalized_at"])<=now.astimezone(timezone.utc)


def save(auth,mid,ratings,category,comments="",edit=False,expected=None,request_id=None):
    if (type(mid)!=int or not isinstance(ratings,(list,tuple)) or len(ratings)!=5
        or any(type(x)!=int or not 1<=x<=5 for x in ratings) or category not in CATEGORIES):
        raise Denied("Choose all five ratings from 1 to 5 and a feedback category.")
    if not isinstance(comments,str) or len(comments)>config.FEEDBACK_LIMIT or "\x00" in comments:
        raise Denied(f"Use up to {config.FEEDBACK_LIMIT} characters.")
    with transaction(auth.path) as db:
        sid=auth._check(db,SELF)["student_id"]
        now=auth.clock().astimezone(timezone.utc)
        stamp=requests.instant(now)
        request=requests.active(db,mid,stamp)
        if not request or (request_id is not None and request["request_id"]!=request_id):
            raise Denied("This feedback request is not active. Refresh your requests.")
        row=db.execute("SELECT "+MEAL+","+REVIEW+BASE+" AND a.student_id=? AND a.menu_id=?",(sid,mid)).fetchone()
        if not row or not completed(menu.unpack(row),now):
            raise Denied("Choose a completed meal with finalized present attendance.")
        values=(*ratings,category,comments.strip(),stamp,sid,mid)
        if edit:
            if row["request_id"]!=request["request_id"] or not editable(row["created_at"],now) or expected!=(row["updated_at"] or row["created_at"]):
                raise Denied("Editing expired or the response changed. Refresh history.")
            db.execute("""UPDATE feedback SET rating=?,taste=?,quality=?,quantity=?,hygiene=?,category=?,
                comments=?,updated_at=? WHERE student_id=? AND menu_id=?""",values)
        else:
            if row["feedback_id"]:
                raise Denied("Feedback already received for this meal.")
            db.execute("""INSERT INTO feedback(rating,taste,quality,quantity,hygiene,category,comments,
                created_at,student_id,menu_id,updated_at,request_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*values,stamp,request["request_id"]))
        finished=auth.clock().astimezone(timezone.utc)
        if not request["opens_at"]<=requests.instant(finished)<request["closes_at"] or (
                edit and not editable(row["created_at"],finished)):
            raise Denied("The request closed during submission.")
        auth._check(db,SELF)


def validate(filters):
    first,last,kind,rating,category,food=filters
    try:
        if (date.fromisoformat(first)<=date.fromisoformat(last) and kind in ("All Meals",*menu.KINDS)
            and rating in ("All ratings","1","2","3","4","5") and category in ("All categories",*CATEGORIES)):
            return
    except (TypeError,ValueError):
        pass
    raise Denied("Check the filters and ordered YYYY-MM-DD dates.")


def personal(auth,filters=ALL):
    validate(filters)
    first,last,kind,rating,_,_=filters
    now=auth.clock().astimezone(timezone.utc)
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        sid=auth._check(db,SELF)["student_id"]
        stamp=requests.instant(now)
        windows={r["menu_id"]:dict(r) for r in db.execute(
            "SELECT * FROM feedback_requests WHERE "+requests.LIVE,(stamp,stamp))}
        rows=db.execute("SELECT "+MEAL+","+REVIEW+",f.comments"+BASE+"""
          AND a.student_id=? AND m.meal_date BETWEEN ? AND ?
          AND (?='All Meals' OR m.meal_type=?) ORDER BY m.meal_date DESC,m.menu_id DESC""",
          (sid,first,last,kind,kind))
        waiting,history=[],[]
        for row in rows:
            d=menu.unpack(row)
            if completed(d,now):
                window=windows.get(d["menu_id"])
                d["editable"]=bool(window and window["request_id"]==d["request_id"]
                                   and editable(d["created_at"],now))
                if d["editable"]:
                    d["closes_at"]=window["closes_at"]
                if not d["feedback_id"]:
                    if window:
                        d.update(window)
                        waiting.append(d)
                elif rating=="All ratings" or str(d["rating"])==rating:
                    history.append(d)
        waiting.sort(key=lambda x:x['closes_at'])
        return waiting,history


def summarize(rows,eligible):
    def rate(n,total):
        return 100*n/total if total else None
    n=len(rows)
    stars=Counter(r["rating"] for r in rows)
    groups=defaultdict(list)
    trend=defaultdict(list)
    for r in rows:
        groups[r["meal_type"]].append(r["rating"])
        trend[r["meal_date"]].append(r["rating"])
    ranks={k:mean(v) for k,v in groups.items() if len(v)>=config.FEEDBACK_MINIMUM}
    top=" / ".join(k for k in ranks if ranks[k]==max(ranks.values())) if len(ranks)>=2 else None
    return dict(n=n,eligible=eligible,average=mean(r["rating"] for r in rows) if rows else None,
                positive=rate(stars[4]+stars[5],n),low=rate(stars[1]+stars[2],n),neutral=stars[3],
                participation=rate(n,eligible),stars=stars,top=top,
                categories=Counter(r["category"] or "Unclassified" for r in rows),
                meals={k:(len(v),mean(v)) for k,v in groups.items()},
                trend={k:(len(v),mean(v)) for k,v in sorted(trend.items())})


def recommendations(summary,services):
    tips=[]
    count=summary["n"]
    categories=summary["categories"]
    if count>=config.FEEDBACK_MINIMUM:
        if summary["low"]>=30 and categories["Taste improvement"]>=3:
            tips.append(f"{summary['low']:.1f}% low among {count} replies, {categories['Taste improvement']} taste concerns. Review the menu and comments.")
        measured=[v for v in services if v["wasted"] is not None and v["prepared"]]
        if len(measured)>=3 and categories["Serving quantity"]>=3:
            pct=100*sum(v["wasted"] for v in measured)/sum(v["prepared"] for v in measured)
            if pct>=config.WASTE_HIGH:
                tips.append(f"{pct:.1f}% waste over {len(measured)} services and {categories['Serving quantity']} portion concerns in {count} replies. Review portion sizes.")
    closed=[v for v in services if v["booked"] and v["booked"]==v["marked"] and v["target"] is not None]
    if len(closed)>=3:
        over=sum(v["prepared"]>float(v["target"])*(1+config.PREPARATION_TOLERANCE/100) for v in closed)
        absent=100*(1-sum(v["present"] for v in closed)/sum(v["booked"] for v in closed))
        if over>=3 and absent>=10:
            tips.append(f"{absent:.1f}% no-shows and {over} above-target preparations across {len(closed)} services. Review bookings and preparation plans.")
    if len(services)<7:
        tips.append(f"{len(services)} completed meals in scope. Collect at least seven comparable finalized rolls before forecasting.")
    return tips


def aggregate(db,filters,now,comments=False):
    validate(filters)
    first,last,kind,rating,category,food=filters
    args=(first,last,kind,kind)
    scope=" AND m.meal_date BETWEEN ? AND ? AND (?='All Meals' OR m.meal_type=?)"
    services={}
    for row in db.execute("SELECT "+MEAL+""",p.prepared_kg prepared,p.recommended_kg target,
        w.wasted_kg wasted,count(a.attendance_id) booked,count(a.attended) marked,sum(a.attended) present
        FROM menu m LEFT JOIN attendance a ON m.menu_id=a.menu_id AND a.booking_status='Confirmed'
        LEFT JOIN food_preparation p ON m.menu_id=p.menu_id LEFT JOIN food_wastage w USING(preparation_id)
        WHERE m.finalized_at IS NOT NULL AND m.is_cancelled=0"""+scope+" GROUP BY m.menu_id",args):
        d=menu.unpack(row)
        if completed(d,now) and food.casefold() in " ".join(d["food_items"]).casefold():
            services[d["menu_id"]]=d
    eligible=sum(v["present"] or 0 for v in services.values())
    cols="m.menu_id,m.meal_type,m.meal_date,"+REVIEW+(",f.comments" if comments else "")
    rows=[dict(r) for r in db.execute("SELECT "+cols+BASE+scope+""" AND f.feedback_id IS NOT NULL
          AND (?='All ratings' OR f.rating=?) AND (?='All categories' OR f.category=?)
          ORDER BY f.created_at DESC,f.feedback_id DESC""",(*args,rating,rating,category,category))
          if r["menu_id"] in services]
    data=summarize(rows,eligible)
    data["tips"]=recommendations(data,list(services.values()))
    if comments:
        data["recent"]=rows[:20]
    return data


def dashboard(auth,filters=ALL):
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,ADMIN)
        return aggregate(db,filters,auth.clock(),True)

