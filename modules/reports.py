"""Authorized snapshots shared by preview, tables, charts and local exports."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import re

from modules import analytics as a, maintenance as store, menu, wastage
from modules.password_manager import Denied

PAGE="Reports"
TYPES=("Daily Mess Report","Weekly Mess Report","Monthly Management Report","Attendance Report",
       "Food Preparation Report","Food Wastage Report","Financial Loss Report","Complete Management Report")
EXT={"PDF":".pdf","Excel":".xlsx","CSV":""}
GRAPH=(("Prepared vs wasted",),("Waste by period","Bookings vs attendance"),
       ("Preparation","Estimated loss"),("Bookings vs attendance",),("Preparation",),
       ("Waste rate",),("Estimated loss",),("Waste by period","Food utilization","Bookings vs attendance"))
# Column suffixes specify the exported units. Percent values here are points.
SUMMARY=("Period","Prepared kg","Measured base kg","Waste kg","Waste %","Loss INR","Measured","Pending")
ROLL=("Period","Booked","Finalized","Present","Absent","Pending","Attendance %","No-show %")
NOTES=("Missing values are N/A. Pending measurements are excluded from the waste denominator.",
       "Loss uses the historical rate and rounds each meal to paise. Attendance uses finalized marks.",
       "Reasons are reported observations. Preparation variance is independent of measured waste.")


def rupees(paise):
    return None if paise is None else D(paise)/100


def summarize(key,d):
    return (key,d["food"],d["matched"],d["waste"],d["percent"],rupees(d["loss"]),d["measured"],d["pending"])


def roll(key,d):
    return (key,d["bookings"],d["closed"],d["present"],d["absent"],d["open"],d["attendance"],d["noshow"])


def groups(records,interval):
    grouped=defaultdict(list)
    for row in records:
        grouped[a.bucket(row["day"],interval)].append(row)
    return {k:a.aggregate(v) for k,v in grouped.items()}


def preview(auth,title=TYPES[0],filters=a.DEFAULT,charts=True,demo=False,cancelled=lambda:False,extended=False):
    auth.authorize(PAGE)
    if title not in TYPES:
        raise Denied("Select a report type.")
    i=TYPES.index(title)
    def extra(db,first,last,kind):
        from modules import feedback,prediction
        auth._check(db,prediction.PAGE)
        auth._check(db,feedback.ADMIN)
        scope=(str(first),str(last),kind,*feedback.ALL[3:])
        return feedback.aggregate(db,scope,auth.clock()),prediction.snapshots(db,first,last,kind)
    data=a.report(auth,tuple(filters),cancelled,details=True,extension=extra if extended else None)
    if not data or cancelled():
        raise Denied("Preview cancelled.")
    records=data["records"]
    totals=data["total"]
    tables={}
    def add(name,headers,rows):
        tables[name]=(headers,list(rows))
    add("Summary",SUMMARY,[summarize("Selection",totals)])
    series={k:v for k,v in data["series"].items() if v["services"]}
    add("Period totals",SUMMARY,(summarize(k,d) for k,d in series.items()))
    if i in (0,1,2,3,7):
        add("Attendance",ROLL,[roll("Selection",totals)]+[roll(k,d) for k,d in series.items()])
    if i in (1,2,6,7):
        add("Meal comparison",SUMMARY,(summarize(k,d) for k,d in data["meals"].items()))
    if i in (1,6) and data["interval"]!="Daily":
        add("Daily totals",SUMMARY,(summarize(k,d) for k,d in groups(records,"Daily").items()))
    if i==6 and data["interval"]!="Monthly":
        add("Monthly totals",SUMMARY,(summarize(k,d) for k,d in groups(records,"Monthly").items()))
    menus,attendance,prep,waste,loss=[],[],[],[],[]
    for r in records:
        if cancelled():
            raise Denied("Preview cancelled.")
        d=a.aggregate([r])
        r.update(severity=d["severity"],confirmed=r["bookings"])
        key=(r["day"],r["meal_type"])
        if i in (0,7):
            menus.append((*key,"Cancelled" if r["is_cancelled"] else "Scheduled",
                          " • ".join(menu.items(r["food_items"])),d["bookings"],d["present"],d["open"]))
        if i==3 and not r["is_cancelled"]:
            attendance.append((*key,*roll("",d)[1:]))
        if r["preparation_id"] is None:
            continue
        if i in (2,4,7):
            grams=D(r["serving_grams"]) if r["serving_grams"] else D(str(r["serving_size_kg"]))*1000
            buffer=D(r["buffer_pct"] or str(r["buffer_percentage"]))
            prep.append((*key,grams,buffer,d["target"],d["food"],d["delta"],d["variance"],
                         "Reconstructed" if r["reconstructed"] else "Snapshot"))
        if i in (0,5,7):
            waste.append((*key,d["food"],d["waste"],d["percent"],d["severity"],d["per"],
                          r["reason"] or ("Unknown" if d["measured"] else None),rupees(d["loss"])))
        if i in (0,6,7):
            loss.append((*key,rupees(r["rate"]),d["waste"],rupees(d["loss"]),
                         "Pending" if not d["measured"] else "Priced" if d["priced"] else "No rate"))
    if i in (0,7):
        add("Menu",("Date","Meal","Status","Food items","Booked","Present","Pending"),menus)
    if i==3:
        add("Meal attendance",("Date","Meal",*ROLL[1:]),attendance)
    if i in (2,4,7):
        add("Food preparation",("Date","Meal","Serving g","Buffer %","Target kg","Actual kg","Delta kg","Delta %","Estimate"),prep)
    if i in (0,5,7):
        add("Food wastage",("Date","Meal","Prepared kg","Waste kg","Waste %","Severity","g per guest","Reason","Loss INR"),waste)
    if i in (0,6,7):
        add("Financial loss",("Date","Meal","Rate INR/kg","Waste kg","Loss INR","Cost status"),loss)
    if i in (2,5,7):
        add("Wastage reasons",SUMMARY,(summarize(k,d) for k,d in data["reasons"].items()))
    if i in (2,7):
        add("Preparation trend",("Period","Target kg","Actual kg","Delta kg","Delta %"),
            ((k,d["target"],d["food"],d["delta"],d["variance"]) for k,d in series.items()))
    if extended:
        from modules.prediction import performance
        summary,history=data["extra"]
        add("Satisfaction",("Responses","Eligible","Participation %","Mean rating","Positive %","Low %"),
            [tuple(summary[k] for k in ("n","eligible","participation","average","positive","low"))])
        add("Forecast performance",("Meal","Model","Phase","Meals","MAE","RMSE","Bias","Under %"),
            [(*key,v["n"],v["mae"],v["rmse"],v["bias"],v["under"]) for key,v in performance(history).items()])
        add("Forecast history",("Date","Meal","Model","Phase","Booked","Predicted","Actual","Error","Food kg"),
            [(r["day"],r["kind"],r["method"],r["phase"],r["bookings"],r["predicted"],r["actual"],r["error"],r["kg"])
             for r in history if r["latest"] and not r["is_cancelled"]])
    tips=wastage.recommendations(records)
    if extended:
        tips.extend(summary["tips"])
        tips.append("Forecast errors use the last snapshot per meal, method and phase. Associations do not establish cause.")
    if not tips:
        tips=["No review rule triggered for this selection." if records else "No matching services for this period."]
    add("Review notes",("Recommendations and data notes",),[(x,) for x in tips+list(NOTES)])
    return dict(extended=extended,title=title,filters=tuple(filters),data=data,tables=tables,charts=GRAPH[i] if charts else (),
                period=f"{data['first']} to {data['last']}",demo=demo,
                stamp=auth.clock().astimezone().isoformat(timespec="seconds"))


def metadata(s):
    t=s["data"]["total"]
    return [("Source","DEMO DATA" if s["demo"] else "Hostel Mess"),("Report",s["title"]),
            ("Dates",s["period"]),("Filters"," / ".join(s["filters"][:3])),("Generated",s["stamp"]),
            ("Coverage",f"{t['measured']} of {t['measured']+t['pending']} measured · {t['priced']} priced"),
            ("Services",str(t["services"]))]


def filename(s):
    data=s["data"]
    return ("DEMO_DATA_" if s["demo"] else "")+s["title"].replace(" ","_")+"_"+str(data["first"])+(
        "_to_"+str(data["last"]) if data["first"]!=data["last"] else "")


def destination(folder,stem,fmt):
    if fmt not in EXT or not isinstance(stem,str) or not re.fullmatch(r"[\w -]{1,125}",stem) or stem!=stem.strip():
        raise Denied("Use a plain file name without extension or special characters.")
    if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])",stem):
        raise Denied("Reserved Windows name.")
    folder=Path(folder).resolve()
    if not folder.is_dir():
        raise Denied("Choose an existing folder.")
    path=folder/(stem+EXT[fmt])
    if path.is_symlink() or path.exists() and (fmt=="CSV" or not path.is_file()):
        raise Denied("Choose another name. Existing folders are preserved.")
    return path


def _record(auth,s,fmt,path,status):
    with store.catalogue(auth.path) as db:
        db.execute("INSERT INTO exports(title,filters,format,name,period,generated,status,charts) VALUES(?,?,?,?,?,?,?,?)",
                   (s["title"],json.dumps([*s["filters"],True] if s["extended"] else s["filters"]),fmt,str(path),s["period"],s["stamp"],status,bool(s["charts"])))


def available(row):
    path=Path(row["name"])
    if row["status"]!="Verified" or path.is_symlink():
        return False
    if row["format"]=="CSV":
        return (path/"Report_details.csv").is_file() and (path/"Summary.csv").is_file()
    return path.is_file() and path.suffix==EXT.get(row["format"])


def history(auth,remove=None):
    auth.authorize(PAGE)
    with store.catalogue(auth.path) as db:
        if remove is not None:
            db.execute("DELETE FROM exports WHERE id=?",(remove,))
        return [dict(r,available=available(r))
                for r in db.execute("SELECT * FROM exports ORDER BY id DESC")]


def fresh(auth,s):
    current=preview(auth,s["title"],s["filters"],bool(s["charts"]),s["demo"],extended=s["extended"])
    if current["data"]!=s["data"] or current["tables"]!=s["tables"]:
        raise Denied("Records or dates changed. Refresh preview before exporting.")
    return current


def export(auth,s,fmt,folder=None,stem=None,overwrite=False):
    from modules import report_files
    auth.authorize(PAGE)
    if folder is None:
        folder=store.home(auth.path)/"reports"
        folder.mkdir(mode=0o700,exist_ok=True)
    target=destination(folder,filename(s) if stem is None else stem,fmt)
    existing=target.stat() if target.exists() else None
    if existing and overwrite is not True:
        raise Denied("File already exists. Confirm replacement or choose another name.")
    current=fresh(auth,s)
    try:
        with TemporaryDirectory(dir=target.parent,prefix=".mess-") as tmp:
            stage=Path(tmp)/target.name
            report_files.write(stage,current,fmt)
            fresh(auth,s)
            if existing:
                if target.is_symlink() or target.stat()!=existing:
                    raise Denied("Destination changed. Choose a new name.")
                os.replace(stage,target)
            elif fmt=="CSV" or os.name=="nt":
                stage.rename(target)
            else:
                os.link(stage,target)
    except Exception as error:
        _record(auth,current,fmt,target,"Failed")
        if isinstance(error,Denied):
            raise
        raise Denied("Export failed. Check free space, fonts, folder permissions and open files.") from error
    _record(auth,current,fmt,target,"Verified")
    return target



