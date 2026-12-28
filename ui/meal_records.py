"""Student choices and administrator roll calls in the dashboard shell."""
from datetime import date, timedelta
from math import ceil
from modules import attendance as a, menu as m
from modules.dashboard_service import period
from ui import components as ui
from ui.dashboard import grid, heading, metric, panel, text, menu_button
from ui.food_menu import entry, pick, parse, line
from ui.student_management import ManagedPage, action, bar
from ui.theme import GREEN, NAVY, SLATE, INK, AMBER, SUCCESS, RED, WHITE

ALL = "All meals"
BOOK = ("All bookings","Confirmed","Cancelled","Not Booked")
MARK = ("All marks","Pending","Present","Absent","Not Applicable")


def pct(rate):
    return "Not Available" if rate is None else f"{rate:.2f}%"


def field(row,value,hint,width=136):
    box = entry(row,value,width)
    box.configure(placeholder_text=hint)
    box.pack(side="left",padx=(0,7))
    return box


def badge(box,label):
    color = {"Present":SUCCESS,"Confirmed":SUCCESS,"Absent":RED,"Pending":AMBER,
             "Booking Open":SUCCESS,"Not Scheduled":AMBER}.get(label,SLATE)
    text(box,"  "+label+"  ",13,INK if color==AMBER else WHITE,True,
         fg_color=color,corner_radius=6).pack(anchor="w",padx=12,pady=3)


class Records(ManagedPage):
    def __init__(self,app,permission):
        super().__init__(app)
        self.permission = permission
        self.admin = permission==a.ADMIN
        self.history = permission==a.HISTORY
        self.day = self.end = self.today()
        self.kind = "Breakfast" if self.admin else ALL
        self.status = BOOK[0]
        self.mark = MARK[0]
        self.search = self.room = self.department = ""
        self.mode = "This Month" if self.history else "Today"
        self.page = 0
        self.draft = {}
        self.selected = set()
        self.timer = None
        self.base = None
        self.meal = None
        if self.history:
            self.day,self.end = period(self.mode,self.day)

    def today(self):
        return m.now(self.app.auth).date()

    def stop(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        super().stop()

    def guard(self,proceed):
        if self.app.busy or self.app.dialog:
            return True
        if not self.draft:
            return False
        def discard():
            old = self.draft
            self.draft = {}
            proceed()
            if self.app.management is self and self.app.dialog:
                self.draft = old
        self.confirm("Discard unsaved attendance?","The highlighted changes will be lost.","Discard",discard,True)
        return True

    def start(self,view="directory"):
        self.clear(view)
        self.notice = text(self.body,"Loading…",14,GREEN,True,wraplength=660)
        self.notice.pack(anchor="w",padx=8,pady=4)

    def listing(self,message=""):
        if self.app.busy or self.app.dialog:
            return
        self.start()
        self.selected.clear()
        if self.admin:
            args = (self.day,self.kind,self.search,self.department,self.room,
                    "" if self.status==BOOK[0] else self.status,
                    "" if self.mark==MARK[0] else self.mark,self.page,8)
            self.request(lambda auth:a.roster(auth,*args),lambda r:self.roll(r,message))
        else:
            args = (self.day,self.end,self.history or self.mode=="Bookings",
                    "" if self.kind==ALL else self.kind,
                    "" if self.status==BOOK[0] else self.status,self.mode=="Upcoming")
            self.request(lambda auth:a.personal(auth,*args),lambda r:self.schedule(r,message))

    def switch(self,mode):
        today = self.today()
        if mode=="Tomorrow":
            first = last = today+m.DAY
        elif mode=="Previous month":
            last = today.replace(day=1)-m.DAY
            first = last.replace(day=1)
        elif mode in ("Upcoming","Bookings"):
            first,last = (today,date.max) if mode=="Upcoming" else (date.min,today)
        else:
            first,last = period(mode,today)
        self.day,self.end,self.mode,self.page = first,last,mode,0
        self.listing()

    def apply(self):
        try:
            first,last = parse(self.first.get() or "0002-01-01"),parse(self.last.get() or "9998-12-31")
            if last<first:
                raise ValueError
        except ValueError:
            return self.message("Enter ordered dates as YYYY-MM-DD.",RED)
        self.day,self.end,self.mode,self.page = first,last,"Custom",0
        self.listing()

    def pages(self,n,size):
        if n<=size:
            return
        row = bar(self.body)
        def turn(delta):
            self.page += delta
            self.listing()
        if self.page:
            action(row,"Previous",lambda:turn(-1))
        if (self.page+1)*size<n:
            action(row,"Next",lambda:turn(1))
        text(row,f"Page {self.page+1} of {ceil(n/size)}").pack(side="left")

    def schedule(self,result,message):
        self.name,meals,stats = result
        self.message(message or f"{self.name}   ·   {self.mode}   ·   {len(meals)} records")
        row = bar(self.body)
        modes = ("Today","This Week","This Month","Previous month") if self.history else (
            "Today","Tomorrow","This Week","Upcoming","Bookings")
        for mode in modes:
            label = {"Bookings":"Booking history","Upcoming":"Upcoming bookings"}.get(mode,mode)
            action(row,label,lambda v=mode:self.switch(v),"primary" if mode==self.mode else "secondary",max(80,len(label)*9))
        row = bar(self.body)
        self.first = field(row,self.day if self.day!=date.min else "","From date",125)
        self.last = field(row,self.end if self.end!=date.max else "","To date",125)
        pick(row,self.kind,(ALL,*m.KINDS),lambda k:setattr(self,"kind",k),117)
        pick(row,self.status,BOOK+("Present","Absent","Pending","Booking Closed","Booking Open"),
             lambda v:setattr(self,"status",v),148)
        action(row,"Apply",self.apply,"primary",85)
        if self.history:
            cards = grid(self.body,4)
            for i,(title,value) in enumerate(zip(("Confirmed","Attended","Missed","Attendance"),
                    (stats["confirmed"],stats["present"],stats["absent"],pct(stats["percent"])))):
                metric(cards,i,4,title,str(value),"Filtered" if i==0 else "Final / legacy","Check")
        slots = {(d["meal_date"],d["meal_type"]):d for d in meals}
        if not self.history and self.mode not in ("Upcoming","Bookings") and self.status==BOOK[0] and (self.end-self.day).days<7:
            dates = [str(self.day+i*m.DAY) for i in range((self.end-self.day).days+1)]
        else:
            dates = sorted({key[0] for key in slots},reverse=self.history or self.mode=="Bookings")
        self.pages(len(dates),7)
        if not dates:
            line(self.body,"No matching records. Try another period or filter.",wrap=610)
        self.options = {}
        self.countdowns = []
        if not self.history:
            row = bar(self.body)
            action(row,"Select available meals",self.select_all,width=190)
            self.review_button = action(row,"Review selected (0)",self.review,"primary",185)
            action(row,"Clear selection",lambda:self.select_all(False),width=140)
        for iso in dates[self.page*7:self.page*7+7]:
            heading(self.body,date.fromisoformat(iso).strftime("%A, %d %B %Y"))
            cards = grid(self.body,3)
            for i,k in enumerate(m.KINDS):
                if self.kind not in (ALL,k):
                    continue
                d = slots.get((iso,k))
                if not d and (self.history or self.mode in ("Bookings","Upcoming") or self.status!=BOOK[0]):
                    continue
                card = panel(cards)
                card.grid(row=0,column=i,sticky="nsew",padx=5,pady=4)
                line(card,k,NAVY,True)
                if not d:
                    badge(card,"Not Scheduled")
                    continue
                badge(card,d["status"])
                line(card," • ".join(d["food_items"]),INK,True)
                if self.history:
                    line(card,"Booking   "+d["booking"])
                    badge(card,d["attendance"])
                    line(card,"Roll   "+d["final"])
                    continue
                line(card,"Service   "+d["serving_time"]+" – "+d["service_end_time"])
                line(card,"Deadline\n"+d["booking_deadline"])
                if d["dietary_information"]:
                    line(card,d["dietary_information"])
                line(card,"Your booking",NAVY,True)
                badge(card,d["booking"])
                if d["status"] in ("Booking Open","Upcoming"):
                    clock = text(card,"",13,INK,True,fg_color=AMBER,corner_radius=5)
                    clock.pack(anchor="w",padx=12,pady=4)
                    self.countdowns.append((d,clock))
                if d["status"]=="Booking Open":
                    cancel = d["booking"]=="Confirmed"
                    ui.button(card,"Cancel Booking" if cancel else "Confirm Meal",
                              lambda d=d,c=cancel:self.review([d],c),"danger" if cancel else "primary",158,34).pack(pady=5)
                    if not cancel:
                        button = ui.button(card,"Select",lambda i=d["menu_id"]:self.toggle(i),"secondary",158,32)
                        button.pack(pady=5)
                        self.options[d["menu_id"]] = (d,button)
        if self.countdowns:
            self.tick()

    def tick(self):
        self.timer = None
        now = m.now(self.app.auth)
        for d,clock in self.countdowns:
            if m.status(d,now)!=d["status"] and not self.app.dialog and not self.app.busy:
                return self.listing("Availability changed. Review your choices.")
            seconds = max(0,int((m.local(d["booking_deadline"])-now).total_seconds()))
            clock.configure(text=f"  {seconds//3600}h {seconds//60%60:02}m {seconds%60:02}s left  ")
        self.timer = self.root.after(1000,self.tick)

    def toggle(self,mid):
        self.selected.symmetric_difference_update({mid})
        self.paint_selection()

    def select_all(self,yes=True):
        self.selected = set(self.options) if yes else set()
        self.paint_selection()

    def paint_selection(self):
        for mid,(_,button) in self.options.items():
            button.configure(text="Selected" if mid in self.selected else "Select")
        self.review_button.configure(text=f"Review selected ({len(self.selected)})")

    def review(self,chosen=None,cancel=False):
        if chosen is None:
            chosen = [self.options[i][0] for i in sorted(self.selected)]
        if not chosen:
            return self.message("Select available meals first.",RED)
        expected = {d["menu_id"]:a.signature(d) for d in chosen}
        lines = [self.name+f"   ·   {len(chosen)} meal(s)"]
        for d in chosen:
            lines.append(f"{d['meal_date']}   {d['meal_type']}   {d['serving_time']}\nCancel before {d['booking_deadline']}")
            if len(chosen)==1:
                lines.append(" • ".join(d["food_items"]))
        if cancel:
            lines.append("This meal will leave your expected food demand.")
        def commit():
            self.request(lambda auth:a.book(auth,list(expected),cancel,expected),
                         lambda _:self.listing("Booking cancelled." if cancel else "Booking confirmed."),True)
        self.confirm("Cancel booking?" if cancel else "Confirm your meals","\n\n".join(lines),
                     "Cancel Booking" if cancel else "Confirm Booking",commit,cancel,back="Go Back")

    def filter_roll(self,reset=False):
        if self.app.busy or self.app.dialog:
            return
        try:
            day = parse(self.date_box.get())
        except ValueError:
            return self.message("Use YYYY-MM-DD.",RED)
        def apply():
            self.day,self.kind,self.page = day,self.next_kind,0
            self.search,self.department,self.room = ("","","") if reset else tuple(f.get().strip() for f in self.filters)
            if reset:
                self.mark,self.status = MARK[0],BOOK[0]
            self.listing()
        if (day,self.next_kind)!=(self.day,self.kind) and self.guard(apply):
            return
        apply()

    def roll(self,result,message):
        self.meal,self.stats,self.rows,count = result
        d = self.meal
        token = (d["menu_id"],d["attendance_version"]) if d else None
        if self.draft and self.base!=token:
            self.message("The roll changed. Discard the stale draft and reload.",RED)
            action(bar(self.body),"Discard draft",lambda:self.guard(self.listing))
            return
        self.base = token
        self.next_kind = self.kind
        self.message(message or f"{self.day}   ·   {self.kind}   ·   {count} matching bookings")
        row = bar(self.body)
        self.date_box = field(row,self.day,"Date")
        pick(row,self.kind,m.KINDS,lambda k:setattr(self,"next_kind",k),125)
        action(row,"Load meal",self.filter_roll,"primary",115)
        action(row,"Reset filters",lambda:self.filter_roll(True),width=122)
        if not d:
            line(self.body,"No meal scheduled. Choose another date or meal.",wrap=620)
            return
        status = "Finalized" if d["finalized_at"] else d["status"]
        line(self.body,f"{status}   ·   {d['serving_time']} – {d['service_end_time']}   ·   "+" • ".join(d["food_items"]),NAVY,True,660)
        cards = grid(self.body,5)
        values = [self.stats[k] for k in ("confirmed","present","absent","pending")]+[pct(self.stats["percent"])]
        for i,(title,v) in enumerate(zip(("Confirmed","Present","Absent","Pending","Attendance"),values)):
            metric(cards,i,5,title,str(v),"Saved" if i!=4 else "Resolved","Check",RED if i==2 else GREEN)
        row = bar(self.body)
        self.filters = [field(row,self.search,"Name, ID or room",186),field(row,self.department,"Department",145),field(row,self.room,"Room",88)]
        self.filters[0].bind("<Return>",lambda e:self.filter_roll())
        pick(row,self.status,BOOK[:3],lambda v:setattr(self,"status",v),120)
        pick(row,self.mark,MARK,lambda v:setattr(self,"mark",v),132)
        self.editable = not d["finalized_at"] and status in ("In Service","Completed")
        row = bar(self.body)
        action(row,"Apply filters",self.filter_roll,width=119)
        if self.editable:
            menu_button(row,"Bulk actions",[("Select visible",self.select_visible),
                ("Selected present",lambda:self.bulk(1)),("Selected absent",lambda:self.bulk(0)),
                ("Selected pending",lambda:self.bulk(None)),
                ("Visible pending to absent",lambda:self.bulk(0,True))],146).pack(side="left",padx=5)
            action(row,"Save Attendance",self.save,"primary",155)
            action(row,"Finalize Attendance",self.finalize,width=174)
        if not self.stats["confirmed"]:
            line(self.body,"No eligible confirmed bookings.",wrap=600)
        elif not self.rows:
            line(self.body,"No matching students.",wrap=600)
        self.pages(count,8)
        self.table = ui.frame(self.body)
        self.table.pack(fill="x",padx=6,pady=4)
        self.draw_rows()

    def draw_rows(self):
        for child in self.table.winfo_children():
            child.destroy()
        self.controls = {}
        for i,w in enumerate((4,14,21,8,12,13,14,14)):
            self.table.columnconfigure(i,weight=w)
        for i,title in enumerate(("No.","Reg. no.","Student","Room","Dept.","Booking","Mark","Actions")):
            text(self.table,title,12,NAVY,True).grid(row=0,column=i,sticky="w",padx=3,pady=6)
        for index,r in enumerate(self.rows,1):
            aid = r["attendance_id"]
            enabled = r["booking_status"]=="Confirmed" and not self.meal["is_cancelled"]
            value = self.draft.get(aid,(None,r["attended"]))[1]
            mark = a.MARK[value] if enabled else "N/A"
            vals = [str(self.page*8+index),r["registration_number"],r["full_name"],r["room_number"],
                    r["department"],r["booking_status"],mark]
            for i,(v,width) in enumerate(zip(vals,(4,10,16,6,10,10,9))):
                label = v if len(v)<=width else v[:width-1]+"…"
                color = {"Present":SUCCESS,"Absent":RED,"Confirmed":SUCCESS}.get(v,SLATE)
                changed = i==6 and aid in self.draft
                if changed:
                    label += " *"
                text(self.table,label,12,INK if changed or v=="Pending" else color,i>=5,
                     fg_color=AMBER if changed or v=="Pending" else WHITE,wraplength=width*7).grid(
                         row=index,column=i,sticky="w",padx=3,pady=5)
            choices = [("View student",lambda r=r:self.details(r))]
            if self.editable and enabled and r["eligible"]:
                choices += [(title,lambda v=v,r=r:self.set_mark(r,v)) for v,title in a.MARK.items()]
                choices.append(("Toggle selection",lambda i=aid:self.choose(i)))
            elif enabled and self.meal["finalized_at"]:
                choices.append(("Correct mark",lambda r=r:self.correction(r)))
            button = menu_button(self.table,"Chosen" if aid in self.selected else "Actions",choices,91)
            button.grid(row=index,column=7,pady=3)
            self.controls[aid] = button
            if self.editable and enabled and r["eligible"]:
                import tkinter as tk
                for key,v in (("p",1),("a",0),("r",None)):
                    tk.Frame.bind(button,"<Key-"+key+">",lambda e,r=r,v=v:self.set_mark(r,v),add="+")
        if self.draft:
            self.message(f"{len(self.draft)} unsaved changes   ·   Save before finalizing.",NAVY)

    def choose(self,aid):
        self.selected.symmetric_difference_update({aid})
        self.draw_rows()

    def select_visible(self):
        self.selected = {r["attendance_id"] for r in self.rows if r["booking_status"]=="Confirmed" and r["eligible"]}
        self.draw_rows()

    def details(self,r):
        self.confirm("Student details","\n".join(str(r[k]) for k in ("full_name","registration_number",
                     "department","room_number","academic_year","booking_status")),"Done",lambda:None)

    def set_mark(self,r,v):
        if self.app.busy or self.app.dialog:
            return
        a.stage(self.draft,r,v)
        self.draw_rows()
        import tkinter as tk
        tk.Frame.focus_set(self.controls[r["attendance_id"]])

    def bulk(self,value,remaining=False):
        if remaining and self.meal["status"]!="Completed":
            return self.message("Wait until the service ends.",RED)
        targets = []
        for r in self.rows:
            aid = r["attendance_id"]
            old = self.draft.get(aid,(None,r["attended"]))[1]
            if r["eligible"] and r["booking_status"]=="Confirmed" and (remaining or aid in self.selected):
                if old!=value and (not remaining or old is None):
                    targets.append(r)
        if not targets:
            return self.message("No matching changes on this page.",RED)
        def apply():
            for r in targets:
                a.stage(self.draft,r,value)
            self.selected.clear()
            self.draw_rows()
        scope = "visible pending" if remaining else "selected visible"
        self.confirm("Review bulk changes",f"{self.day}   {self.kind}\n{len(targets)} {scope} students → {a.MARK[value]}\nExisting marks in this selection will change. Save to commit.",
                     "Apply changes",apply,value==0)

    def saved(self,message):
        self.draft.clear()
        self.page = 0
        self.listing(message)

    def save(self):
        if not self.draft:
            return self.message("No changes to save.",SLATE)
        args = (*self.base,self.draft.copy())
        self.request(lambda auth:a.save(auth,*args),lambda _:self.saved("Attendance saved."),True)

    def finalize(self):
        if self.draft:
            return self.message("Save your changes first.",RED)
        s = self.stats
        if self.meal["status"]!="Completed" or not s["confirmed"] or s["pending"]:
            return self.message("Service must end with every confirmed booking resolved.",RED)
        args = (*self.base,s,True)
        self.confirm("Finalize attendance?",f"{self.day}   {self.kind}   ·   All bookings\n"
                     f"Confirmed {s['confirmed']}   Present {s['present']}   Absent {s['absent']}\n"
                     f"Pending {s['pending']}   Attendance {pct(s['percent'])}\nOrdinary editing will be locked.",
                     "Finalize",lambda:self.request(lambda auth:a.finalize(auth,*args),
                     lambda _:self.saved("Attendance finalized."),True))

    def correction(self,r):
        if self.app.busy or self.app.dialog:
            return
        self.start("correction")
        old = r["attended"]
        heading(self.body,"Correct finalized attendance")
        self.message(f"{self.day}   {self.kind}   ·   {r['full_name']}   ·   {a.MARK[old]} → {a.MARK[1-old]}",NAVY)
        reason = field(bar(self.body),"","Reason for correction",445)
        line(self.body,"Confirm your administrator password",wrap=420)
        password = ui.field(bar(self.body),True)
        password.pack(fill="x")
        def submit():
            args = (*self.base,r["attendance_id"],old,1-old,reason.get(),password.get())
            password.delete(0,"end")
            self.request(lambda auth:a.correct(auth,*args),lambda _:self.saved("Correction recorded."),True)
        row = bar(self.body)
        action(row,"Record correction",submit,"primary",165)
        action(row,"Go Back",self.listing)

