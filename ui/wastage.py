"""Administrator workspace for measured waste and historical estimates."""
from decimal import Decimal
import json

from modules import menu, wastage as w
from modules.estimation import fmt, money, NA
from modules.password_manager import Denied
from ui.dashboard import chip, grid, heading, metric, panel, text
from ui.food_menu import entry, line, parse, pick
from ui.preparation import card, data_table, fields
from ui.student_management import ManagedPage, action, bar
from ui.theme import GREEN, NAVY, RED, SLATE, SUCCESS


def kg(g):
    return fmt(Decimal(g)/1000) if g is not None else "—"


def pct(value):
    return fmt(value,"%") if value is not None else "—"


def explain(data):
    parts = [data[k] for k in w.PARTS]
    breakdown = "" if parts[0] is None else " · unserved / plate / other (g) " + " / ".join(map(str,parts))
    return f"{kg(data['wasted'])}{breakdown} · {data['reason'] or 'Unknown'} · {data['notes'] or 'No remarks'}"


def totals(data):
    n = data["measured"]
    count = n+data["pending"]
    state = "Partial" if data["pending"] else "Complete" if n else "No preparation"
    return f"{state}   ·   {n} of {count} measured   ·   {data['pending']} pending"


def label(box,value,color=SLATE,bold=False):
    line(box,value,color,bold,630)


class Tracker(ManagedPage):
    permission = w.PAGE

    def __init__(self,app):
        super().__init__(app)
        self.reset_values()

    def reset_values(self):
        self.first = self.last = menu.now(self.app.auth).date()
        self.filters = dict(kind=None,reason=None,level=None,search="",sort="Date",desc=True,page=1)
        self.tab = "Daily overview"

    def start(self,view):
        self.clear(view)
        self.notice = text(self.body,"Loading…",14,NAVY,True,wraplength=640)
        self.notice.pack(anchor="w",padx=9,pady=2)

    def listing(self,message=""):
        self.start("directory")
        first,last = self.first,self.last
        args = self.filters.copy() if self.tab=="History" else {}
        def load(auth):
            if self.tab=="Summaries":
                periods = w.periods(menu.now(auth).date())
                periods["Selection"] = first,last
                return {key:w.report(auth,*bounds) for key,bounds in periods.items()}
            return w.report(auth,first,first if self.tab=="Daily overview" else last,**args)
        self.request(load,lambda result:self.render(result,message))

    def switch(self,name):
        self.tab = name
        self.filters["page"] = 1
        self.listing()

    def reset(self):
        name = self.tab
        self.reset_values()
        self.switch(name)

    def dates(self,name):
        self.first,self.last = w.periods(menu.now(self.app.auth).date())[name]
        self.switch(self.tab)

    def apply(self):
        try:
            first = parse(self.from_field.get())
            last = parse(self.to_field.get()) if self.tab!="Daily overview" else first
            if last<first:
                raise ValueError
        except ValueError:
            return self.message("Use ordered YYYY-MM-DD dates.",RED)
        self.first,self.last = first,last
        if self.tab=="History":
            self.filters.update(self.next_filters,search=self.search.get())
        self.switch(self.tab)

    def controls(self):
        row = bar(self.body)
        for name in ("Daily overview","History","Summaries"):
            action(row,name,lambda name=name:self.switch(name),"active" if name==self.tab else "secondary",135)
        action(row,"Refresh",self.listing,width=88)
        action(row,"Reset Filters",self.reset,"link",112)
        row = bar(self.body)
        daily = self.tab=="Daily overview"
        text(row,"Meal date" if daily else "From",14,NAVY,True).pack(side="left",padx=5)
        self.from_field = entry(row,self.first,122)
        self.from_field.pack(side="left",padx=5)
        if not daily:
            text(row,"to").pack(side="left")
            self.to_field = entry(row,self.last,122)
            self.to_field.pack(side="left",padx=5)
        action(row,"Apply",self.apply,"primary",85)
        if daily:
            for name in ("Today","Yesterday"):
                action(row,name,lambda name=name:self.dates(name),width=105)
        else:
            pick(row,"Quick range",w.periods(menu.now(self.app.auth).date()),self.dates,160)
        if self.tab=="History":
            row = bar(self.body)
            f = self.next_filters = self.filters.copy()
            for key,title,choices,width in (("kind","All meals",menu.KINDS,135),
                ("level","All levels",w.LEVELS,148),("reason","All reasons",w.REASONS,265)):
                pick(row,f[key] or title,(title,*choices),
                     lambda v,k=key,t=title:f.update({k:None if v==t else v}),width)
            row = bar(self.body)
            text(row,"Search",14,NAVY,True).pack(side="left",padx=5)
            self.search = entry(row,f["search"],170)
            self.search.pack(side="left",padx=7)
            self.search.bind("<Return>",lambda event:self.apply())
            pick(row,f["sort"],w.SORT,lambda v:f.update(sort=v),116)
            pick(row,"Descending" if f["desc"] else "Ascending",("Descending","Ascending"),
                 lambda v:f.update(desc=v=="Descending"),135)
            action(row,"Search",self.apply,"primary",90)

    def render(self,result,message):
        self.message(message or "Measured waste   /   "+self.tab,NAVY if not message else SUCCESS)
        self.controls()
        if self.tab=="Summaries":
            return self.period_tables(result)
        d = result
        top = d["top"]
        pending = d["pending"]
        heading(self.body,"Daily totals" if self.tab=="Daily overview" else "Filtered totals",totals(d))
        box = grid(self.body,3)
        for i,values in enumerate((
            ("Food prepared",kg(d["prepared"]),"Actual quantity","Food Estimation",NAVY),
            ("Measured waste",kg(d["wasted"]),"Recorded only","Wastage Tracker",GREEN),
            ("Recorded waste %",pct(d["percent"]),d["severity"],"Wastage Tracker",
             {"High":RED,"Low":SUCCESS}.get(d["severity"],SLATE)),
            ("Estimated loss",money(d["loss"]),"Historical price","Cash",NAVY),
            ("Unrecorded",str(pending),"Pending measurements" if pending else "None pending","Calendar",SLATE),
            ("Highest waste %",top["meal_type"] if top else "—",
             top["meal_date"]+" · "+pct(top["percent"]) if top else "No ratio","Meal Attendance",NAVY))):
            metric(box,i,3,*values)
        row = bar(self.body)
        chip(row,d["severity"]).pack(side="left",padx=3)
        if pending:
            chip(row,"Pending").pack(side="left")
        text(row,f"   Measured base   {kg(d['base']) if d['measured'] else '—'}     ·     Non-wasted   {kg(d['remaining'])}",
             14,NAVY,True).pack(side="left")
        if self.tab=="Daily overview":
            heading(self.body,"Meal measurements",str(self.first))
            for kind in menu.KINDS:
                record = next((r for r in d["rows"] if r["meal_type"]==kind),None)
                if record:
                    self.meal(record)
                else:
                    label(card(self.body),kind+"    ·    No recorded preparation",SLATE,True)
        else:
            heading(self.body,"Measurement history",f"{d['count']} matches")
            if not d["count"]:
                label(card(self.body),"No matches. Check the dates or reset filters.")
            for record in d["rows"]:
                self.meal(record,True)
            row = bar(self.body)
            page = self.filters["page"]
            if page>1:
                action(row,"Previous",lambda:self.page(page-1))
            text(row,f"Page {page}   ").pack(side="left")
            if page*6<d["count"]:
                action(row,"Next",lambda:self.page(page+1))
        self.advice(d)

    def page(self,page):
        self.filters.update(page=page)
        self.listing()

    def meal(self,r,history=False):
        box = card(self.body)
        row = bar(box)
        title = (r["meal_date"]+"    " if history else "")+r["meal_type"]
        text(row,title,16,NAVY,True).pack(side="left",padx=8)
        chip(row,r["severity"]).pack(side="left",padx=6)
        done = r["waste_id"] is not None
        chip(row,"Recorded" if done else "Pending").pack(side="left",padx=6)
        action(row,"Details",lambda:self.open(r,False),width=78)
        action(row,"Edit Measurement" if done else "Record Wastage",lambda:self.open(r,True),
               "secondary" if done else "primary",155)
        label(box,("Cancelled   ·   " if r["is_cancelled"] else "")+r["food"])
        data_table(box,["Prepared","Waste","Non-wasted","Waste %","Cost / kg","Est. loss"],
                   [[kg(r["prepared"]),kg(r["wasted"]),kg(r["remaining"]),pct(r["percent"]),
                     money(r["rate"]),money(r["loss"])]],[100,95,110,90,115,115],set(range(6)))
        if history:
            label(box,f"{r['reason'] or ('Unknown' if done else '—')}   ·   By {r['username'] or '—'}   ·   Updated {r['updated_at'] or r['recorded_at'] or '—'}")

    def advice(self,d):
        heading(self.body,"Recommendations","Based on selected records")
        self.tips_box = box = card(self.body)
        for tip in d["tips"] or ["No rule triggered for this selection."]:
            label(box,tip,NAVY,True)
        label(box,"Reported observations do not establish a cause.")

    def period_tables(self,results):
        heading(self.body,"Calendar summaries","Monday to Sunday   ·   All meals")
        self.period_box = data_table(self.body,["Period","Prepared","Waste","Waste %","Est. loss","g / attendee","Done","Pending"],
            [[k,kg(d["prepared"]),kg(d["wasted"]),pct(d["percent"]),money(d["loss"]),
              fmt(d["per"],"") if d["per"] is not None else "—",str(d["measured"]),str(d["pending"])]
             for k,d in results.items()],[102,93,82,75,103,75,47,65],set(range(1,8)))
        data_table(self.body,["Period","Highest waste %","Most reported observation"],
            [[k,(r["meal_type"]+" · "+r["meal_date"]+" · "+pct(r["percent"])) if (r:=d["top"]) else "—",
              d["common"] or "—"] for k,d in results.items()],[140,250,240],set())
        d = results["Selection"]
        heading(self.body,"Estimated loss",totals(d))
        for key,title in (("meal_type","Meal"),("reason","Reported reason")):
            data_table(self.body,[title,"Recorded","Measured","Estimated loss"],
                [[name or "Unknown",str(v["measured"]),kg(v["wasted"]),money(v["loss"])]
                 for name,v in d["groups"][key].items() if v["measured"]],[255,95,120,150],{1,2,3})
        self.advice(d)

    def open(self,r,editing):
        self.request(lambda auth:w.detail(auth,r["preparation_id"]),
                     lambda data:self.show_record(*data,editing))

    def show_record(self,r,trail,editing):
        self.start("form" if editing else "details")
        self.record = r
        self.message(f"{r['meal_date']}    /    {r['meal_type']}    /    Preparation #{r['preparation_id']}",NAVY)
        label(card(self.body),r["food"],NAVY,True)
        data_table(self.body,["Recommended","Prepared","Confirmed","Attended","Cost / kg"],
            [[fmt(r["recommended_kg"]),kg(r["prepared"]),str(r["confirmed"]),
              str(r["actual"]) if r["actual"] is not None else NA,money(r["rate"])]],[142,117,110,124,131],set(range(5)))
        if r["waste_id"]:
            box = card(self.body)
            label(box,("Original for correction" if editing else "Current measurement")+"   ·   "+explain(r),NAVY,True)
            label(box,f"Measured {r['measured_at'] or r['recorded_at']}   ·   By {r['username'] or NA}   ·   Revision {r['revision']}")
        if editing:
            return self.form()
        if r["waste_id"]:
            self.result(r)
        heading(self.body,"Correction history")
        if not trail:
            label(card(self.body),"No corrections recorded.")
        for item in trail:
            box = card(self.body)
            label(box,f"Revision {item['revision']}   ·   {item['username']}   ·   {item['corrected_at']}",NAVY,True)
            label(box,"Before   "+explain(json.loads(item["previous_values"])))
            label(box,"After      "+explain(json.loads(item["updated_values"])))
            label(box,"Explanation   "+item["explanation"])
        action(bar(self.body),"Back",self.listing)

    def form(self,blank=False):
        r = self.record
        editing = bool(r["waste_id"])
        heading(self.body,"Correct measurement" if editing else "Record measured waste","Local time   ·   Whole grams")
        row = bar(self.body)
        self.mode = "Components" if not blank and r["plate_g"] is not None else "Total only"
        self.unit = "kg"
        self.reason = r["reason"] if not blank and r["reason"] in w.REASONS else "Unknown"
        pick(row,self.mode,("Total only","Components"),self.change_mode,153)
        pick(row,"kg",("kg","g"),self.change_unit,82)
        text(row,"Reason  ",14,NAVY,True).pack(side="left")
        pick(row,self.reason,w.REASONS,self.change_reason,267)
        self.weights = panel(self.body)
        self.weights.pack(fill="x",padx=6)
        self.change_mode(self.mode,blank)
        spec = [("notes","Remarks · required for Other","" if blank else r["notes"] or "")]
        if editing:
            spec.append(("correction","Correction reason",""))
        else:
            spec.append(("measured_at","Measured at · YYYY-MM-DD HH:MM",menu.now(self.app.auth).strftime("%Y-%m-%d %H:%M")))
        self.inputs = fields(self.body,spec)
        self.exception = False
        if r["is_cancelled"]:
            label(card(self.body),"Cancelled meal. Document the actual discarded food in remarks.",RED,True)
            pick(bar(self.body),"Discard not confirmed",("Discard not confirmed","Confirm discard"),
                 lambda v:setattr(self,"exception",v=="Confirm discard"),230)
        row = bar(self.body)
        action(row,"Calculate",self.calculate,width=112)
        action(row,"Save Measurement",lambda:self.calculate(True),"primary",170)
        action(row,"Clear Form",self.clear_form,width=112)
        action(row,"Cancel",lambda:self.guard(self.listing) or self.listing(),width=92)
        self.output = panel(self.body)
        self.invalidate()
        for field in self.inputs.values():
            field.bind("<KeyRelease>",self.invalidate)
        self.original = self.values()

    def clear_form(self):
        self.start("form")
        self.message(f"{self.record['meal_date']}    /    {self.record['meal_type']}    /    Prepared {kg(self.record['prepared'])}",NAVY)
        if self.record["waste_id"]:
            label(card(self.body),"Original   "+explain(self.record))
        self.form(True)

    def invalidate(self,event=None):
        if hasattr(self,"output") and self.output.winfo_exists():
            self.output.pack_forget()

    def change_reason(self,v):
        self.reason = v
        self.invalidate()

    def change_unit(self,v):
        # Convert existing measurements when the display unit changes.
        if v==self.unit:
            return
        for field in self.amounts.values():
            raw = field.get()
            if not raw:
                continue
            field.delete(0,"end")
            try:
                grams = w.quantity(raw,self.unit)[0]
                field.insert(0,str(grams) if v=="g" else fmt(Decimal(grams)/1000,""))
            except Denied:
                pass
        self.unit = v
        self.invalidate()

    def change_mode(self,v,blank=True):
        self.invalidate()
        self.mode = v
        for child in self.weights.winfo_children():
            child.destroy()
        keys = ("wasted",) if v=="Total only" else w.PARTS
        titles = ("Total measured waste",) if len(keys)==1 else ("Unserved discarded","Plate waste","Other discarded")
        self.amounts = fields(self.weights,[(k,title,"" if blank or self.record[k] is None else
            fmt(Decimal(self.record[k])/1000,"")) for k,title in zip(keys,titles)])

        for field in self.amounts.values():
            field.bind("<KeyRelease>",self.invalidate)

    def values(self):
        data = {k:v.get() for k,v in self.inputs.items()}
        data.update(unit=self.unit,reason=self.reason,exception=self.exception)
        amounts = [v.get() for v in self.amounts.values()]
        if len(amounts)==1:
            data["total"] = amounts[0]
        else:
            data["parts"] = amounts
        return data

    def guard(self,proceed):
        if self.app.busy or self.app.dialog:
            return True
        if self.original is None or self.values()==self.original:
            return False
        def discard():
            self.original = None
            proceed()
        self.confirm("Discard changes?","Unsaved measurements will be lost.","Discard",discard,True)
        return True

    def result(self,d,parent=None):
        box = card(parent or self.body)
        row = bar(box)
        chip(row,d["severity"]).pack(side="left")
        text(row,f"    {kg(d['wasted'])}   ·   {pct(d['percent'])}    |    Estimated loss   {money(d['loss'])}",
             16,NAVY,True,wraplength=475).pack(side="left")
        label(box,f"Non-wasted   {kg(d['remaining'])}     ·     Waste per attendee   {fmt(d['per'],' g')}")
        return box

    def calculate(self,save=False):
        for child in self.output.winfo_children():
            child.destroy()
        self.output.pack(fill="x",padx=6)
        data = self.values()
        r = self.record
        try:
            d = w.preview(r,now=menu.now(self.app.auth),**data)
        except Denied as err:
            label(self.output,str(err),RED,True)
            self.app.layout.canvas.yview_moveto(1)
            return
        self.result(d,self.output)
        self.app.layout.canvas.yview_moveto(1)
        if save:
            d.update(zip(w.PARTS,d["components"]))
            message = f"{r['meal_date']}   ·   {r['meal_type']}   ·   Prepared {kg(r['prepared'])}\n"
            if r["waste_id"]:
                message += "Before   "+explain(r)+"\nCorrection   "+data["correction"]+"\n"
            else:
                message += "Measured   "+data["measured_at"]+"\n"
            message += "Save   "+explain(d)+f"\n{pct(d['percent'])}   ·   Estimated loss {money(d['loss'])}"
            self.confirm("Confirm measurement",message,"Confirm save",
                lambda:self.request(lambda auth:w.save(auth,r,True,**data),
                    lambda _:self.listing("Measurement saved."),True))

