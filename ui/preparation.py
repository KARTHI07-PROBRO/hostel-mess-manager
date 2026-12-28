"""Administrator estimation, comparison and kitchen measurements."""
from decimal import Decimal
import config
from modules import estimation as e, menu
from modules.password_manager import Denied
from ui import components as ui
from ui.dashboard import grid, heading, panel, text
from ui.food_menu import entry, line, parse, pick
from ui.student_management import ManagedPage, action, bar
from ui.theme import AMBER, GREEN, INK, NAVY, RED, SLATE, SUCCESS, WHITE


def card(parent):
    box = panel(parent)
    box.pack(fill="x",padx=6,pady=5)
    return box


def fields(parent,spec):
    row = grid(parent,len(spec))
    result = {}
    for i,(key,title,value) in enumerate(spec):
        holder = panel(row)
        holder.grid(row=0,column=i,padx=5,pady=3,sticky="nsew")
        line(holder,title,NAVY,True,205)
        field = entry(holder,value)
        field.pack(fill="x",padx=12,pady=(1,9))
        result[key] = field
    return result


def data_table(parent,headers,rows,widths,numbers):
    box = card(parent)
    for i,width in enumerate(widths):
        box.columnconfigure(i,weight=width,uniform="measure")
    for j,row in enumerate([headers,*rows]):
        for i,value in enumerate(row):
            color = {"Within Target":SUCCESS,"Above Target":INK,"Below Target":INK}.get(value,NAVY if not j else SLATE)
            highlight = value in ("Above Target","Below Target","Pending")
            cell = text(box,value,12,color,not j or i==0,wraplength=width-7,
                        fg_color=AMBER if highlight else WHITE)
            if i in numbers:
                cell.configure(anchor="e",justify="right")
            pad = (9,3) if i==0 or i==9 else (3,9) if i==len(headers)-1 else 3
            cell.grid(row=j,column=i,sticky="ew",padx=pad,pady=7)
    return box


def price_text(v):
    return "" if v["paise"] is None else str(Decimal(v["paise"])/100)


class Preparation(ManagedPage):
    permission = e.PAGE

    def __init__(self,app):
        super().__init__(app)
        self.day = menu.now(app.auth).date()
        self.kind = "Breakfast"
        self.days = 14
        self.timer = None
        self.dirty = None
        self.slot = None

    def stop(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        super().stop()

    def guard(self,proceed):
        if self.app.dialog or self.app.busy:
            return True
        if self.dirty is None or self.form_data()==self.dirty:
            return False
        def discard():
            old = self.dirty
            self.dirty = None
            proceed()
            if self.app.management is self and self.app.dialog:
                self.dirty = old
        self.confirm("Discard preparation edits?","Your measurement has not been saved.","Discard",discard,True)
        return True

    def start(self,view):
        self.clear(view)
        self.dirty = None
        self.notice = text(self.body,"Loading…",14,NAVY,True,wraplength=660)
        self.notice.pack(anchor="w",padx=10,pady=(3,1))

    def listing(self,message="",keep=None):
        if self.app.dialog or self.app.busy:
            return
        self.start("directory")
        args = self.day,self.kind,self.days
        self.request(lambda auth:e.report(auth,*args),lambda data:self.render(data,message,keep))

    def load_selection(self):
        try:
            self.day = parse(self.date_field.get())
        except ValueError:
            return self.message("Enter a date in YYYY-MM-DD format.",RED)
        self.kind = self.next_kind
        self.days = int(self.period.split()[0])
        self.listing()

    def poll(self):
        self.timer = None
        if self.app.dialog or self.app.busy or self.pending:
            self.timer = self.root.after(3000,self.poll)
            return
        args = self.day,self.kind,self.days
        def updated(data):
            if data!=self.data:
                keep = self.inputs() if self.slot and self.inputs()!=self.defaults else None
                self.render(data,"Booking or menu data changed. Review the new figures.",keep)
            else:
                self.timer = self.root.after(12000,self.poll)
        self.request(lambda auth:e.report(auth,*args),updated)

    def render(self,data,message="",keep=None):
        self.start("directory")
        def predict():
            self.app.forecast_selection=(self.day,self.kind)
            self.app.navigate("Smart Prediction")
        action(bar(self.body),"Smart Prediction",predict,width=180)
        self.data = data
        self.slot = data["slots"][self.kind]
        self.next_kind = self.kind
        self.period = f"{self.days} days"
        self.message(message or f"{self.kind}   ·   {self.day.strftime('%A, %d %B %Y')}",SUCCESS if message else NAVY)
        row = bar(self.body)
        self.date_field = entry(row,str(self.day),132)
        self.date_field.pack(side="left",padx=(0,8))
        self.date_field.bind("<Return>",lambda event:self.load_selection())
        pick(row,self.kind,menu.KINDS,lambda k:setattr(self,"next_kind",k),130)
        pick(row,self.period,("7 days","14 days","30 days"),lambda v:setattr(self,"period",v),118)
        action(row,"Calculate",self.load_selection,"primary",115)
        action(row,"Reset",self.reset,width=90)
        if self.slot:
            self.calculator(keep)
        else:
            cancelled = self.kind in data["cancelled"]
            line(card(self.body),"Meal cancelled. No estimate is available." if cancelled else
                 "No menu scheduled. Choose another meal or add one in Food Menu.",SLATE,True,620)
        self.daily_box = self.daily()
        self.history_box = self.history()
        if self.slot:
            self.timer = self.root.after(12000,self.poll)

    def reset(self):
        self.day,self.kind,self.days = menu.now(self.app.auth).date(),"Breakfast",14
        self.listing()

    def calculator(self,keep):
        s = self.slot
        d,v = s["meal"],s["values"]
        box = card(self.body)
        mode = s["source"]
        label = {"Live":"Live estimate   ·   Bookings may change",
                 "Final":"Final booking estimate",
                 "Reconstructed":"Reconstructed   ·   Original cutoff unverified",
                 "Upcoming":"Upcoming   ·   Booking has not opened"}[mode]
        if s["record"]:
            label += "   ·   Preparation recorded"
        text(box,"  "+label+"  ",13,INK if mode!="Final" else WHITE,True,
             fg_color=AMBER if mode!="Final" else GREEN,corner_radius=6,wraplength=620).pack(anchor="w",padx=14,pady=(9,3))
        line(box,"  •  ".join(d["food_items"]),NAVY,True,650)
        line(box,f"{s['status']}   ·   Deadline {d['booking_deadline']}   ·   Service {d['serving_time']} – {d['service_end_time']}",wrap=645)
        cards = grid(self.body,3)
        self.metrics = {}
        for i,(key,title) in enumerate((("active","Active students today"),("count","Eligible confirmations"),
                ("base","Base requirement"),("extra","Additional buffer"),("target","Recommended quantity"),
                ("actual","Actual prepared"))):
            holder = panel(cards)
            holder.grid(row=i//3,column=i%3,sticky="nsew",padx=5,pady=4)
            text(holder,title,13,SLATE,True).pack(anchor="w",padx=13,pady=(8,0))
            value = text(holder,"—",21,GREEN if key=="target" else NAVY,True,wraplength=198)
            value.pack(anchor="w",padx=13,pady=(1,8))
            self.metrics[key] = value
        self.metrics["active"].configure(text=str(self.data["active"]))
        self.metrics["count"].configure(text=str(v["count"]))
        self.metrics["actual"].configure(text=e.fmt(v["actual"]) if v["actual"] is not None else "Pending",
                                         fg_color=WHITE if v["actual"] is not None else AMBER)
        self.defaults = (str(v["grams"]),str(v["buffer"]),price_text(v))
        g,b,r = keep or self.defaults
        self.fields = fields(self.body,[("grams","Serving per student (g)",g),("buffer","Extra buffer (%)",b),
                                        ("rate","Cost per kg (₹)",r)])
        self.fields["rate"].configure(placeholder_text="Optional for preview")
        for field in self.fields.values():
            field.bind("<KeyRelease>",lambda event:self.calculate())
        row = bar(self.body)
        action(row,"Recalculate",self.recalculate,"primary",120)
        action(row,"Use menu defaults",self.menu_defaults,width=155)
        action(row,"Reset calculation",self.listing,width=145)
        action(row,"Update Preparation" if s["record"] else "Record Preparation",self.form,"primary",173)
        self.hint = text(self.body,"",13,SLATE,True,wraplength=650)
        self.hint.pack(anchor="w",padx=10,pady=4)
        self.detail = ui.frame(self.body)
        self.detail.pack(fill="x",padx=5,pady=4)
        self.calculate()

    def inputs(self):
        return tuple(f.get().strip() for f in self.fields.values())

    def menu_defaults(self):
        d = self.slot["meal"]
        for key,value in (("grams",d["grams"]),("buffer",d["buffer_percentage"])):
            self.fields[key].delete(0,"end")
            self.fields[key].insert(0,str(value))
        self.calculate()

    def recalculate(self):
        if self.calculate():
            self.listing(keep=self.inputs())

    def calculate(self):
        for w in self.detail.winfo_children():
            w.destroy()
        g,b,rate = self.inputs()
        try:
            v = e.preview(self.slot,g,b,rate or None)
        except Denied as exc:
            self.hint.configure(text=str(exc),text_color=RED)
            for key in ("base","extra","target"):
                self.metrics[key].configure(text="—")
            return None
        for key in ("base","extra","target"):
            self.metrics[key].configure(text=e.fmt(v[key]))
        custom = self.inputs()!=self.defaults
        note = "Temporary preview · Menu and daily figures are unchanged." if custom else (
            "Original measurement inputs · Actual and recommended quantities are separate." if self.slot["record"]
            else "Recording opens after the deadline and within the preparation window." if not self.slot["allowed"]
            else "Preparation entry available. Preview changes do not alter the menu.")
        self.hint.configure(text=note,text_color=SLATE)
        status = v["indicator"]
        line(self.detail,"Preparation comparison" + ("   ·   Preview" if custom else ""),NAVY,True,600)
        if v["actual"] is None:
            line(self.detail,"Record the prepared weight to compare it with the recommendation.",wrap=640)
        else:
            line(self.detail,f"Difference   {e.fmt(v['difference'])}     ·     Variance   {e.fmt(v['variance'],'%')}     ·     {status}",
                 SUCCESS if status=="Within Target" else INK,True,640)
        data_table(self.detail,["Estimated cost","Actual cost","Cost difference"],
                   [[e.money(v[k]) for k in ("estimated_cost","actual_cost","cost_difference")]],
                   [215,215,215],{0,1,2})
        line(self.detail,"Variance compares preparation with the estimate. Waste requires a separate measurement.",wrap=630)
        line(self.detail,"Hypothetical comparison   ·   Same portion and buffer",NAVY,True,640)
        if v["full"] is None:
            line(self.detail,"Not Available · No reliable enrollment snapshot for this cutoff.",wrap=645)
        else:
            data_table(self.detail,["Enrollment","Booked","Reduction","Cost reduction","Reduction %"],
                       [[e.fmt(v["full"]),e.fmt(v["target"]),e.fmt(v["reduction"]),e.money(v["reduction_cost"]),
                         e.fmt(v["reduction_pct"],"%")]], [126,119,130,154,116],set(range(5)))
            line(self.detail,"Potential differences only. Verified savings require actual measurements.",wrap=640)
        return v

    def daily(self):
        heading(self.body,"Daily preparation",str(self.day))
        rows = []
        for k,s in self.data["slots"].items():
            if not s:
                rows.append([k]+["—"]*8+["Cancelled" if k in self.data["cancelled"] else "Missing"])
                continue
            v = s["values"]
            state = v["indicator"] if v["actual"] is not None else s["source"]
            rows.append([k," • ".join(s["meal"]["food_items"]),str(v["count"]),e.fmt(v["grams"],""),
                         e.fmt(v["buffer"],""),*[e.fmt(v[j],"") if v[j] is not None else "—"
                         for j in ("base","target","actual","difference")],state])
        table = data_table(self.body,["Meal","Menu","Count","g / person","Extra %","Base kg","Target kg",
                                     "Actual kg","Diff. kg","Status"],rows,
                           [73,100,46,58,43,58,62,61,62,82],set(range(2,9)))
        t = self.data["totals"]
        label = "Complete" if t["complete"] else "Incomplete"
        line(self.body,f"{label}   ·   {t['recorded']} recorded / {t['scheduled']} scheduled   ·   Dashes indicate missing values.",NAVY,True,640)
        data_table(self.body,["Base","Buffer","Recommended","Recorded","Comparable diff."],
                   [[e.fmt(t[k]) for k in ("base","extra","target","actual","difference")]],
                   [115,110,145,125,150],set(range(5)))
        return table

    def history(self):
        heading(self.body,"Attendance insights",f"{self.kind}   ·   Previous {self.days} days")
        box = card(self.body)
        h = self.data["history"]
        if h:
            line(box,f"{h['meals']} comparable finalized meals   ·   Latest {h['date']}   ·   {h['recent']} confirmed but absent",NAVY,True,640)
            data_table(box,["Average bookings","Average present","No-show rate"],
                       [[e.fmt(h["confirmed"],""),e.fmt(h["present"],""),e.fmt(h["no_show"],"%")]],
                       [190,190,190],{0,1,2})
            line(box,"Historical attendance does not reduce the recommendation.",wrap=625)
        else:
            line(box,"Insufficient data. No complete, finalized services in this period.",wrap=630)
        return box

    def form_data(self):
        return tuple(f.get() for f in self.form_fields.values())

    def form(self):
        v = self.calculate()
        if not v:
            return
        if not self.slot["allowed"]:
            return self.message(f"Wait until booking closes and service is within {config.PREPARATION_LEAD_HOURS} hours.",RED)
        old = self.slot["record"]
        if old and any(v[k]!=self.slot["values"][k] for k in ("grams","buffer")):
            return self.message("Reset the calculation first. Recorded portions and buffers are locked.",RED)
        self.start("form")
        self.measurement = v
        self.message(f"{self.kind}   ·   {self.day}   ·   {self.slot['source']} estimate",NAVY)
        heading(self.body,"Update preparation" if old else "Record preparation")
        info = card(self.body)
        line(info," • ".join(self.slot["meal"]["food_items"]),NAVY,True,630)
        line(info,f"{v['count']} expected   ·   {e.fmt(v['grams'],' g')} each   ·   {e.fmt(v['buffer'],'%')} buffer",wrap=640)
        line(info,"Recommended   "+e.fmt(v["target"]),GREEN,True,630)
        self.form_fields = fields(self.body,[("actual","Actual prepared (kg)",str(v["actual"]) if old else ""),
                                             ("rate","Cost per kg (₹)",price_text(v))])
        self.form_fields.update(fields(self.body,[("remarks","Administrator remarks",(old or {}).get("remarks") or ""),
                                             ("reason","Difference reason",(old or {}).get("difference_reason") or "")]))
        self.dirty = self.form_data()
        row = bar(self.body)
        action(row,"Update Preparation" if old else "Save Preparation",self.save,"primary",180)
        action(row,"Cancel",lambda:self.cancel())
        line(self.body,"Use up to three decimals for kg and two for ₹. Remarks and reason are optional.",wrap=640)

    def cancel(self):
        if not self.guard(self.listing):
            self.listing()

    def save(self):
        actual,rate,remarks,reason = self.form_data()
        v = self.measurement
        try:
            preview = e.calculate(v["count"],v["grams"],v["buffer"],actual,rate)
        except Denied as exc:
            return self.message(str(exc),RED)
        update = bool(self.slot["record"])
        args = (self.slot,v["grams"],v["buffer"],actual,rate,remarks,reason,update)
        def commit():
            self.request(lambda auth:e.record(auth,*args),lambda _:self.listing("Preparation updated." if update else "Preparation saved."),True)
        self.confirm("Update preparation?" if update else "Save preparation?",
                     f"{self.day}   {self.kind}\nExpected {v['count']}   ·   Recommended {e.fmt(v['target'])}\n"
                     f"Actual {e.fmt(preview['actual'])}   ·   {e.money(preview['paise'])} per kg\n"
                     f"Preparation cost {e.money(preview['actual_cost'])}\nThe original menu will stay unchanged.",
                     "Confirm update" if update else "Confirm save",commit)

