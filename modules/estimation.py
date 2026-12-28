"""Food estimates use exact decimal inputs. Stored prices are whole paise per kg."""
from datetime import timedelta
from decimal import Decimal as D, InvalidOperation, ROUND_HALF_UP, localcontext

import config
from database.database import connection, transaction
from database.operations import count_active_students
from modules import menu
from modules.password_manager import Denied

PAGE = "Food Estimation"
NA = "Not Available"


def number(value, name, limit, scale=None):
    try:
        v = D(str(value).strip())
    except (InvalidOperation, ValueError):
        raise Denied(f"Enter a valid {name}.")
    if not v.is_finite() or v < 0 or v > limit or v.as_tuple().exponent < -18:
        raise Denied(f"Check {name}. Use a finite number from 0 to {limit}.")
    if scale is not None and v != v.quantize(D(1).scaleb(-scale)):
        raise Denied(f"Use up to {scale} decimal places for {name}.")
    return v


def price(rupees):
    return int(number(rupees,"cost per kg",10000000,2)*100)


def money(paise):
    if paise is None:
        return NA
    whole, fraction = divmod(abs(paise),100)
    digits = str(whole)
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.insert(0,digits[-2:])
        digits = digits[:-2]
    return ("−" if paise<0 else "")+"₹"+",".join(groups)+f".{fraction:02}"


def fmt(value,unit=" kg"):
    if value is None:
        return NA
    value = D(value).quantize(D(".001"),rounding=ROUND_HALF_UP)
    return (format(value,"f").rstrip("0").rstrip(".") if value else "0")+unit


def cost(kg,paise):
    return int((kg*paise).to_integral_value(rounding=ROUND_HALF_UP))


def calculate(count, grams, buffer, actual=None, rate=None, enrollment=None):
    if type(count) is not int or not 0<=count<=10**12:
        raise Denied("Use a non-negative whole student count.")
    grams = number(grams,"serving grams",1000000)
    if not grams:
        raise Denied("Serving grams must be positive.")
    buffer = number(buffer,"buffer percentage",100)
    actual = number(actual,"prepared kg",1000000,3) if actual is not None else None
    paise = price(rate) if rate is not None else None
    with localcontext() as context:
        context.prec = 72
        base = grams*count/1000
        extra = base*buffer/100
        target = base+extra
        difference = actual-target if actual is not None else None
        variance = difference*100/target if target and difference is not None else None
        indicator = NA
        if variance is not None:
            limit = D(str(config.PREPARATION_TOLERANCE))
            indicator = ("Above Target" if variance>limit else "Below Target" if variance < -limit
                         else "Within Target")
        estimated_cost = cost(target,paise) if paise is not None else None
        actual_cost = cost(actual,paise) if paise is not None and actual is not None else None
        cost_difference = actual_cost-estimated_cost if actual_cost is not None else None
        full = reduction = reduction_pct = reduction_cost = None
        if enrollment is not None and enrollment>=count:
            full = grams*enrollment/1000*(1+buffer/100)
            reduction = full-target
            reduction_pct = reduction*100/full if full else None
            if paise is not None:
                reduction_cost = cost(full,paise)-estimated_cost
        return dict(count=count,grams=grams,buffer=buffer,base=base,extra=extra,target=target,
                    actual=actual,difference=difference,variance=variance,indicator=indicator,
                    paise=paise,estimated_cost=estimated_cost,actual_cost=actual_cost,
                    cost_difference=cost_difference,full=full,reduction=reduction,
                    reduction_pct=reduction_pct,reduction_cost=reduction_cost)


def eligible(db,mid):
    return db.execute("""SELECT count(*) FROM attendance JOIN students USING(student_id)
        JOIN users USING(user_id) WHERE menu_id=? AND booking_status='Confirmed'
        AND is_active=1 AND role='student'""",(mid,)).fetchone()[0]


def _slot(db,d,now,active):
    if d["is_cancelled"]:
        return None
    mid = d["menu_id"]
    status = menu.status(d,now)
    start,_ = menu.bounds(d)
    cutoff = menu.local(d["booking_deadline"])
    record = db.execute("""SELECT p.*,w.wasted_kg FROM food_preparation p
                           LEFT JOIN food_wastage w USING(preparation_id) WHERE p.menu_id=?""",(mid,)).fetchone()
    record = dict(record) if record else None
    grams,buffer = d["grams"],d["buffer_percentage"]
    count = d["cutoff_count"]
    enrollment = active if now<cutoff else None
    if record:
        count = record["expected_count"]
        source = record["estimate_source"] or "Reconstructed"
        if record["estimated_at"]:
            grams,buffer = record["serving_grams"],record["buffer_pct"]
        enrollment = None
    elif now<cutoff:
        count = eligible(db,mid)
        source = "Live" if status=="Booking Open" else "Upcoming"
    else:
        source = "Final" if d["cutoff_tracked"] else "Reconstructed"
        if count is None:
            # Once service starts, later deactivation preserves confirmed history.
            count = eligible(db,mid) if now<start else db.execute(
                "SELECT count(*) FROM attendance WHERE menu_id=? AND booking_status='Confirmed'",(mid,)).fetchone()[0]
    actual = record["prepared_kg"] if record else None
    rate = D(record["cost_per_kg_paise"])/100 if record else None
    values = calculate(count,grams,buffer,actual,rate,enrollment)
    allowed = now>=max(cutoff,start-timedelta(hours=config.PREPARATION_LEAD_HOURS))
    return dict(meal=d,status=status,source=source,record=record,enrollment=enrollment,
                allowed=allowed,values=values)


def preview(slot,grams,buffer,rate=None):
    original = slot["values"]
    return calculate(original["count"],grams,buffer,original["actual"],rate,slot["enrollment"])


def daily(slots):
    rows = [s["values"] for s in slots.values() if s]
    result = {}
    for key in ("base","extra","target","actual","difference"):
        known = [r[key] for r in rows if r[key] is not None]
        result[key] = sum(known,D(0)) if known else None
    result["recorded"] = sum(r["actual"] is not None for r in rows)
    result["scheduled"] = len(rows)
    result["complete"] = len(rows)==result["recorded"]==len(menu.KINDS)
    return result


def insights(db,day,kind,days,now):
    if days not in (7,14,30):
        raise Denied("Choose 7, 14 or 30 days.")
    end = min(day,now.date())
    rows = db.execute("""SELECT m.meal_date,count(*) n,sum(attended) present
        FROM menu m JOIN attendance USING(menu_id)
        WHERE m.meal_date>=? AND m.meal_date<? AND m.meal_type=? AND is_cancelled=0
        AND finalized_at IS NOT NULL AND booking_status='Confirmed'
        GROUP BY menu_id HAVING count(attended)=count(*) ORDER BY m.meal_date DESC""",
        (str(end-days*menu.DAY),str(end),kind)).fetchall()
    if not rows:
        return None
    n = sum(r["n"] for r in rows)
    present = sum(r["present"] for r in rows)
    return dict(meals=len(rows),confirmed=D(n)/len(rows),present=D(present)/len(rows),
                no_show=D(n-present)*100/n,recent=rows[0]["n"]-rows[0]["present"],
                date=rows[0]["meal_date"])


def report(auth,day,kind,days=14):
    if kind not in menu.KINDS:
        raise Denied("Choose a valid meal type.")
    with connection(auth.path,"ro") as db:
        db.execute("BEGIN")
        auth._check(db,PAGE)
        now = menu.now(auth)
        active = count_active_students(db)
        slots = dict.fromkeys(menu.KINDS)
        cancelled = set()
        for row in db.execute("SELECT * FROM menu WHERE meal_date=?",(str(day),)).fetchall():
            d = menu.unpack(row)
            if d["is_cancelled"]:
                cancelled.add(d["meal_type"])
            slots[d["meal_type"]] = _slot(db,d,now,active)
        return dict(active=active,slots=slots,cancelled=cancelled,totals=daily(slots),
                    history=insights(db,day,kind,days,now))


def record(auth,reviewed,grams,buffer,actual,rate,remarks="",reason="",confirm_update=False):
    if not reviewed or not isinstance(reviewed,dict) or "meal" not in reviewed:
        raise Denied("Load the current estimate first.")
    if any(not isinstance(v,str) or len(v.strip())>500 for v in (remarks,reason)):
        raise Denied("Use at most 500 characters per note.")
    mid = reviewed["meal"]["menu_id"]
    with transaction(auth.path) as db:
        uid = auth._check(db,PAGE)["user_id"]
        d = menu._get(db,mid)
        current = _slot(db,d,menu.now(auth),count_active_students(db))
        if not current or current!=reviewed:
            raise Denied("Meal or preparation changed. Refresh and review before saving.")
        if not current["allowed"]:
            raise Denied("Wait for the booking deadline and preparation period.")
        v = calculate(current["values"]["count"],grams,buffer,actual,rate)
        if v["actual"] is None or v["paise"] is None:
            raise Denied("Enter prepared kg and cost per kg.")
        old = current["record"]
        shared = (float(v["actual"]),v["paise"],remarks.strip(),reason.strip(),uid)
        if old:
            if confirm_update is not True:
                raise Denied("Confirm the preparation update.")
            if any(v[k]!=current["values"][k] for k in ("grams","buffer")):
                raise Denied("Recorded estimation inputs are locked.")
            if old["wasted_kg"] is not None and v["actual"]<D(str(old["wasted_kg"])):
                raise Denied("Prepared kg cannot be below the recorded waste weight.")
            db.execute("""UPDATE food_preparation SET prepared_kg=?,cost_per_kg_paise=?,
                remarks=?,difference_reason=?,revised_by=?,revised_at=CURRENT_TIMESTAMP,
                revision=revision+1 WHERE menu_id=?""",(*shared,mid))
        else:
            db.execute("""INSERT INTO food_preparation
                (prepared_kg,cost_per_kg_paise,remarks,difference_reason,recorded_by,
                 menu_id,expected_count,serving_grams,buffer_pct,base_kg,recommended_kg,
                 estimate_source,estimated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
                (*shared,mid,v["count"],str(v["grams"]),str(v["buffer"]),str(v["base"]),
                 str(v["target"]),current["source"]))
        auth._check(db,PAGE)

