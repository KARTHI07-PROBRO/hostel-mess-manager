"""Read-only summaries with inclusive local dates."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
import config
from database.database import connection
from modules import menu, wastage
from modules.password_manager import Denied





def attendance_summary(db, start, end):
    return db.execute("""
        SELECT meal_date, meal_type, m.menu_id,
               COUNT(CASE WHEN booking_status='Confirmed' THEN 1 END) AS confirmed,
               COUNT(CASE WHEN attended=1 THEN 1 END) AS actual,
               COUNT(CASE WHEN attended=0 THEN 1 END) AS absent,
               COUNT(CASE WHEN booking_status='Confirmed' AND attended IS NULL THEN 1 END) AS pending
        FROM menu m LEFT JOIN attendance USING(menu_id)
        WHERE meal_date BETWEEN ? AND ?
        GROUP BY m.menu_id ORDER BY meal_date,m.menu_id
    """, (start, end)).fetchall()


def daily_bookings(db, day):
    return db.execute("""SELECT COUNT(*) FROM menu INNER JOIN attendance USING(menu_id)
                       WHERE meal_date=? AND booking_status='Confirmed'""", (day,)).fetchone()[0]


def food_summary(db, start, end, group="daily"):
    """Sum weights and paise per period. Weekly keys are Monday dates."""
    keys = {"daily": "meal_date", "weekly": "date(meal_date,'-6 days','weekday 1')",
            "monthly": "substr(meal_date,1,7)", "meal": "meal_type"}
    # Only fixed SQL expressions can enter the query. Round each service to paise.
    return db.execute(f"""
        SELECT {keys[group]} AS period, COUNT(p.preparation_id) AS preparations,
               COUNT(w.waste_id) AS measurements,
               round(COALESCE(SUM(prepared_kg),0),3) AS prepared_kg,
               round(SUM(wasted_kg),3) AS wasted_kg,
               SUM((CAST(round(wasted_kg*1000) AS INTEGER)
                             * w.basis_paise + 500) / 1000) AS loss_paise,
               100.0 * SUM(wasted_kg) /
                   NULLIF(SUM(CASE WHEN w.waste_id IS NOT NULL THEN prepared_kg END),0) AS waste_pct
        FROM menu LEFT JOIN food_preparation p USING(menu_id)
                  LEFT JOIN food_wastage w USING(preparation_id)
        WHERE meal_date BETWEEN ? AND ?
        GROUP BY period ORDER BY period
    """, (start, end)).fetchall()


def feedback_summary(db, start, end):
    return db.execute("""SELECT meal_date,meal_type,COUNT(feedback_id) AS responses,
                       AVG(rating) AS average_rating FROM menu LEFT JOIN feedback USING(menu_id)
                       WHERE meal_date BETWEEN ? AND ? GROUP BY menu_id ORDER BY meal_date,menu_id""",
                      (start, end)).fetchall()

PAGE = "Analytics"
PERIODS = ("Today","Yesterday","Last 7 days","Last 30 days","This week","Previous week",
           "This month","Previous month","Last 3 months","Last 6 months","This year","Custom date range")
INTERVALS = ("Daily","Weekly","Monthly")
MEALS = ("All Meals",*menu.KINDS)
DEFAULT = ("Last 7 days","All Meals","Daily","","")
DAY = timedelta(days=1)


def period(today, name, start="", end=""):
    if name in wastage.periods(today):
        return wastage.periods(today)[name]
    if name in PERIODS[2:4]:
        return today-DAY*(int(name.split()[1])-1),today
    if name in PERIODS[8:10]:
        index = today.year*12+today.month-int(name.split()[1])
        return date(index//12,index%12+1,1),today
    if name=="This year":
        return today.replace(month=1,day=1),today
    if name=="Custom date range":
        try:
            a,b = date.fromisoformat(start),date.fromisoformat(end)
            if str(a)==start and str(b)==end and a<=b and 2<=a.year<=b.year<=9998:
                if (b-a).days>3660:
                    raise Denied("Select at most ten years per interactive report.")
                return a,b
        except (TypeError,ValueError):
            pass
    raise Denied("Choose an ordered range of YYYY-MM-DD dates.")


def bucket(day,interval):
    if interval=="Weekly":
        return menu.monday(day)
    if interval=="Monthly":
        return day.replace(day=1)
    return day


# Group attendance before computing weights. A cancelled prepared meal can
# still have an exceptional discard, but never contributes attendance.
SQL = """
SELECT m.meal_date,m.meal_type,m.is_cancelled,m.finalized_at,
       m.serving_size_kg,m.buffer_percentage,p.preparation_id,p.expected_count,
       p.recommended_kg,p.estimate_source,
       CAST(round(p.prepared_kg*1000) AS INTEGER) prepared,
       CAST(round(w.wasted_kg*1000) AS INTEGER) wasted,w.reason,w.basis_paise rate,
       count(a.attendance_id) bookings,
       count(a.attended) marked,
       count(*) FILTER(WHERE a.attended=1) present
FROM menu m LEFT JOIN food_preparation p USING(menu_id)
LEFT JOIN food_wastage w USING(preparation_id)
LEFT JOIN attendance a ON a.menu_id=m.menu_id AND a.booking_status='Confirmed' AND m.is_cancelled=0
WHERE m.meal_date BETWEEN ? AND ? AND (?='All Meals' OR m.meal_type=?)
AND (m.is_cancelled=0 OR p.preparation_id IS NOT NULL)
GROUP BY m.menu_id ORDER BY m.meal_date,m.menu_id
"""


def normalize(row):
    r = dict(row)
    r["day"] = date.fromisoformat(r["meal_date"])
    final = bool(r["finalized_at"]) and not r["is_cancelled"]
    r["actual"] = r["present"] if final else None
    r["closed"] = r["marked"] if final else 0
    r["target"] = None
    r["reconstructed"] = False
    if r["prepared"] is not None:
        r["reconstructed"] = r["estimate_source"] in (None,"Reconstructed")
        if r["recommended_kg"] is not None:
            r["target"] = D(r["recommended_kg"])
        else:
            r["target"] = D(str(r["serving_size_kg"]))*r["expected_count"]*(1+D(str(r["buffer_percentage"]))/100)
    return r


def aggregate(rows):
    d = wastage.summary(rows)
    def kg(key):
        return D(d[key])/1000 if d[key] is not None else None
    closed = sum(r["closed"] for r in rows)
    present = sum(r["actual"] or 0 for r in rows)
    bookings = sum(r["bookings"] for r in rows)
    targets = [r["target"] for r in rows if r["target"] is not None]
    target = sum(targets) if targets else None
    delta = kg("prepared")-target if target is not None else None
    variance = delta*100/target if target else None
    limit = D(str(config.PREPARATION_TOLERANCE))
    status = ("N/A" if variance is None else "Above Target" if variance>limit else
              "Below Target" if variance < -limit else "Within Target")
    return dict(d,services=len(rows),food=kg("prepared"),waste=kg("wasted"),
                matched=kg("base") if d["measured"] else None,left=kg("remaining"),
                priced=sum(r["wasted"] is not None and r["rate"] is not None for r in rows),
                bookings=bookings,closed=closed,open=bookings-closed,
                confirmed=closed or None,present=present if closed else None,
                absent=closed-present if closed else None,
                attendance=D(100)*present/closed if closed else None,
                noshow=D(100)*(closed-present)/closed if closed else None,
                target=target,delta=delta,variance=variance,status=status,
                reconstructed=sum(r["reconstructed"] for r in rows))


def extremes(groups,key,highest=True):
    values = [r[key] for r in groups.values() if r[key] is not None]
    if not values:
        return []
    limit = (max if highest else min)(values)
    return [name for name,r in groups.items() if r[key]==limit]


def report(auth, filters=DEFAULT, cancelled=lambda:False, *, details=False,extension=None):
    name,meal,interval,start,end = filters
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,PAGE)
        if meal not in MEALS or interval not in INTERVALS:
            raise Denied("Check the meal and grouping.")
        first,last = period(menu.now(auth).date(),name,start,end)
        length = (last-first).days+1
        previous = date.fromordinal(max(1,first.toordinal()-length))
        rows,prior = [],[]
        query = SQL
        if details:
            auth._check(db,"Reports")
            query = SQL.replace("SELECT m.meal_date", """SELECT m.food_items,p.serving_grams,p.buffer_pct,
                w.waste_id,w.plate_g,w.revision waste_revision,p.revision prep_revision,
                m.meal_date""")
        for record in db.execute(query,(str(previous),str(last),meal,meal)):
            if cancelled():
                return None
            r = normalize(record)
            (rows if r["day"]>=first else prior).append(r)
        auth._check(db,PAGE)
        extra = extension(db,first,last,meal) if extension else None
    result = analyze(rows,prior,first,last,meal,interval,cancelled)
    if details and result:
        result["records"] = rows
        if extension:
            result["extra"] = extra
    return result


def analyze(rows,prior,first,last,meal,interval,cancelled=lambda:False):
    kinds = menu.KINDS if meal==MEALS[0] else (meal,)
    by_time,by_meal,by_reason,by_day = (defaultdict(list) for _ in range(4))
    for i in range((last-first).days+1):
        by_time.setdefault(bucket(first+DAY*i,interval),[])
    for r in rows:
        kind = r["meal_type"]
        by_time[bucket(r["day"],interval)].append(r)
        by_meal[kind].append(r)
        by_day[r["day"].weekday(),kind].append(r)
        if r["wasted"] is not None:
            by_reason[r["reason"] or "Unknown"].append(r)
    series = {}
    cumulative = 0
    incomplete = False
    for day,group in by_time.items():
        if cancelled():
            return None
        d = aggregate(group)
        incomplete |= d["priced"]<d["measured"]
        cumulative += d["loss"] or 0
        d["running"] = cumulative if d["loss"] is not None and not incomplete else None
        series[day] = d
    totals = aggregate(rows)
    former = aggregate(prior)
    span = (last-first).days+1
    def comparable(sample,d):
        return (d["percent"] is not None and not d["pending"] and
                len(sample)==d["measured"]==span*len(kinds))
    change = None
    if comparable(rows,totals) and comparable(prior,former):
        change = totals["percent"]-former["percent"]
    return dict(first=first,last=last,interval=interval,meal=meal,total=totals,change=change,
                series=series,meals={k:aggregate(by_meal[k]) for k in kinds},
                reasons={k:aggregate(v) for k,v in by_reason.items()},
                heat={(i,k):aggregate(by_day[i,k]) for i in range(7) for k in menu.KINDS})

