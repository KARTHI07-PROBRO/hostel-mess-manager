"""Daily schedules and weekly planning in the shared dashboard."""
from datetime import date
from modules import menu as m
from ui import components as ui
from ui.dashboard import grid, heading, menu_button, metric, panel, text
from ui.student_management import ManagedPage, action, bar
from ui.theme import AMBER, GREEN, INK, NAVY, RED, SLATE, SUCCESS, WHITE


def entry(parent, value="", width=150):
    field = ui.field(parent)
    field.configure(width=width, height=36)
    field.insert(0, str(value))
    return field


def pick(parent, label, choices, callback, width=140):
    def select(value):
        button.configure(text=value+"  ▾")
        callback(value)
    button = menu_button(parent, label, [(v, lambda v=v: select(v)) for v in choices], width)
    button.pack(side="left", padx=(0,8))
    return button


def line(box, value, color=SLATE, bold=False, wrap=195):
    text(box, value, 14, color, bold, wraplength=wrap).pack(anchor="w", padx=14, pady=2)


def parse(raw):
    day = date.fromisoformat(raw)
    if str(day)!=raw or not 2<=day.year<=9998:
        raise ValueError
    return day


class Planner(ManagedPage):
    def __init__(self, app, permission):
        super().__init__(app)
        self.permission = permission
        self.admin = permission=="Food Menu"
        self.day = self.today()
        self.week = False
        self.reset_filters()

    def today(self):
        return m.now(self.app.auth).date()

    def reset_filters(self):
        self.kind, self.state, self.query = "All meals", "All statuses", ""
        self.end = None
        self.offset = 0

    def guard(self, proceed):
        if self.app.busy or self.app.dialog:
            return True
        if self.original is None or self.values()==self.original:
            return False
        def discard():
            original = self.original
            self.original = None
            proceed()
            if self.app.management is self and self.view=="form" and self.original is None:
                self.original = original
        self.confirm("Discard unsaved changes?", "Your changes will be lost.", "Discard", discard, True)
        return True

    def start(self, view, title, note=""):
        self.clear(view)
        heading(self.body,title,note)
        self.notice = text(self.body,"",14,SUCCESS,True,wraplength=640)
        self.notice.pack(anchor="w",padx=8)

    def go(self, day, week=False):
        if not 2<=day.year<=9998:
            return self.message("Choose a date between years 0002 and 9998.",RED)
        self.day, self.week, self.end, self.offset = day, week, None, 0
        self.listing()

    def listing(self, message=""):
        if self.app.busy or self.app.dialog:
            return
        self.start("directory","Food menu" if self.admin else "Your menu")
        self.message(message or "Loading schedule…")
        self.first = m.monday(self.day) if self.week else self.day
        self.last = self.end or self.first + (6 if self.week else 0)*m.DAY
        args = (self.first,self.last,"" if self.kind=="All meals" else self.kind,
                "" if self.state=="All statuses" else self.state,self.query,not self.admin)
        self.request(lambda auth:m.read(auth,*args),lambda result:self.render(result,message))

    def render(self, result, message):
        meals, stats = result
        self.meals = meals
        self.message(message or f"{len(meals)} matching meals   ·   {self.first}   –   {self.last}",GREEN)
        if stats:
            cards = grid(self.body,4)
            for i,(title,note,symbol) in enumerate((("Today","Scheduled","Calendar"),("This week","Scheduled","Check"),
                    ("Upcoming","Future starts","Clock"),("Missing","This week","Food Menu"))):
                metric(cards,i,4,title,str(stats[i]),note,symbol,SLATE if i==3 else GREEN)
        row = bar(self.body)
        step = (7 if self.week else 1)*m.DAY
        action(row,"Previous",lambda:self.go(self.day-step,self.week),width=94)
        self.date_input = entry(row,self.day,132)
        self.date_input.configure(text_color=GREEN)
        self.date_input.pack(side="left",padx=(0,8))
        action(row,"Next",lambda:self.go(self.day+step,self.week),width=72)
        action(row,"Today",lambda:self.go(self.today()),width=76)
        action(row,"Tomorrow",lambda:self.go(self.today()+m.DAY),width=100)
        action(row,"Current week",lambda:self.go(self.today(),True),width=120)
        row = bar(self.body)
        for label,weekly in (("Daily",False),("Weekly",True)):
            action(row,label,lambda w=weekly:self.apply(w),"primary" if self.week==weekly else "secondary",85)
        action(row,"Refresh",self.listing,width=90)
        if self.admin:
            action(row,"Add Meal",self.form,"primary",108)
            action(row,"Copy Menu",self.copy,width=115)
            action(row,"Reset filters",self.reset,width=110)
            row = bar(self.body)
            self.search = entry(row,self.query,175)
            self.search.configure(placeholder_text="Food, type or date")
            self.search.pack(side="left",padx=(0,8))
            self.search.bind("<Return>",lambda e:self.apply(self.week))
            pick(row,self.kind,("All meals",*m.KINDS),lambda v:setattr(self,"kind",v),118)
            pick(row,self.state,("All statuses",*m.STATUSES[1:]),lambda v:setattr(self,"state",v),153)
            self.until = entry(row,self.end or "",135)
            self.until.configure(placeholder_text="End date (opt.)")
            self.until.pack(side="left",padx=(0,8))
            action(row,"Search",lambda:self.apply(self.week,True),"primary",85)
        self.date_input.bind("<Return>",lambda e:self.apply(self.week))
        filtered = self.query or self.kind!="All meals" or self.state!="All statuses"
        dates = sorted({key[0] for key in meals}) if filtered or self.end else [
            str(self.first+i*m.DAY) for i in range((self.last-self.first).days+1)]
        if not meals:
            line(self.body,"No matches. Try another date or reset filters." if filtered else
                 "No meals scheduled yet. Check back later." if not self.admin else "No menu yet. Choose a slot to get started.",wrap=620)
        if len(dates)>7:
            row = bar(self.body)
            if self.offset:
                action(row,"Earlier results",lambda:self.page(-7))
            if self.offset+7<len(dates):
                action(row,"More results",lambda:self.page(7))
        remaining = iter(dates[self.offset:self.offset+7])

        def draw_day():
            self.batch = None
            iso = next(remaining,None)
            if not iso:
                return
            day = date.fromisoformat(iso)
            heading(self.body,day.strftime("%A, %d %B %Y"))
            kinds = [k for k in m.KINDS if not filtered or (iso,k) in meals]
            cards = grid(self.body,len(kinds))
            for i,k in enumerate(kinds):
                box = panel(cards)
                box.grid(row=0,column=i,sticky="nsew",padx=6,pady=5)
                d = meals.get((iso,k))
                state = d["status"] if d else "Not Scheduled"
                color = RED if state=="Cancelled" else SLATE if state in ("Completed","Booking Closed") else SUCCESS
                line(box,k,NAVY,True)
                text(box,state,13,color if d else INK,True,fg_color=WHITE if d else AMBER,corner_radius=6).pack(anchor="w",padx=14)
                if d:
                    for food in d["food_items"]:
                        line(box,food,INK,wrap=195 if len(kinds)>1 else 600)
                    line(box,d["serving_time"]+" – "+d["service_end_time"],NAVY,True)
                    urgent = state=="Booking Open" and m.local(d["booking_deadline"])-m.now(self.app.auth)<=m.timedelta(hours=1)
                    if urgent:
                        text(box,"  Deadline within 1 hour  ",13,INK,True,fg_color=AMBER).pack(anchor="w",padx=14)
                    line(box,"Deadline\n"+d["booking_deadline"])
                    for key in ("dietary_information","special_instructions"):
                        if d[key]:
                            line(box,d[key])
                    if self.admin:
                        ui.button(box,"View details",lambda d=d:self.details(d),"secondary",140,34).pack(pady=10)
                elif self.admin and day>=self.today():
                    ui.button(box,"Add "+k,lambda k=k,day=day:self.form(day,k),"primary",150,34).pack(pady=10)

            self.batch = self.root.after(15,draw_day)
        draw_day()

    def page(self, delta):
        self.offset += delta
        self.listing()

    def reset(self):
        self.reset_filters()
        self.listing()

    def apply(self, week, custom=False):
        try:
            day = parse(self.date_input.get())
            end = parse(self.until.get()) if custom and self.until.get() else None
            if end and end<day:
                raise ValueError
        except ValueError:
            return self.message("Use YYYY-MM-DD and an end date on or after the start.",RED)
        if self.admin:
            self.query = self.search.get().strip()
        self.day,self.end,self.week,self.offset = day,end,week and not end,0
        self.listing()

    def details(self,d):
        self.start("details",d["meal_type"]+"   ·   "+d["meal_date"],d["status"])
        row = bar(self.body)
        action(row,"Back",self.listing,width=90)
        action(row,"Copy meal",lambda:self.copy("Meal",date.fromisoformat(d["meal_date"]),d["meal_type"]))
        if m.bounds(d)[0]>m.now(self.app.auth):
            if d["is_cancelled"]:
                action(row,"Restore",lambda:self.change(d,"Restore"),"primary")
            else:
                action(row,"Edit",lambda:self.form(record=d),"primary",90)
                action(row,"Cancel meal",lambda:self.change(d,"Cancel"),"danger")
                action(row,"Delete",lambda:self.change(d,"Delete"),"danger",95)
                self.reason = entry(self.body)
                self.reason.configure(placeholder_text="Reason required for cancellation")
                self.reason.pack(fill="x",padx=8,pady=6)
        box = panel(self.body)
        box.pack(fill="x",padx=6,pady=8)
        for value in [*d["food_items"],f"Service   {d['serving_time']} – {d['service_end_time']}",
                      "Deadline   "+d["booking_deadline"],f"{d['grams']} g per student   ·   {d['buffer_percentage']}% buffer"]:
            line(box,value,INK,True,620)
        for k in ("special_instructions","dietary_information","admin_notes","cancellation_reason"):
            if d[k]:
                line(box,k.replace("_"," ").title()+"   "+d[k],wrap=620)

    def change(self,d,verb):
        reason = self.reason.get().strip() if verb=="Cancel" else ""
        if verb=="Cancel" and not reason:
            return self.message("Enter a cancellation reason.",RED)
        note = {"Cancel":"Linked bookings will be cancelled. Reason — "+reason[:180],
                "Restore":"Cancelled bookings will stay cancelled.",
                "Delete":"Permanent removal is only for unused mistakes. Prefer cancellation."}[verb]
        self.confirm(verb+" "+d["meal_type"]+" on "+d["meal_date"]+"?",note,verb+" meal",
                     lambda:self.request(lambda a:m.change(a,d["menu_id"],verb,reason,True),
                                         lambda _:self.listing("Schedule updated."),True),verb!="Restore")


    def leave(self,fn):
        if not self.guard(fn):
            fn()

    def form(self,day=None,kind="Breakfast",record=None):
        self.start("form","Edit meal" if record else "Add meal","Local time   ·   24-hour clock")
        d = record or m.defaults(day or self.day,kind)
        self.record = record
        self.fields,self.errors = {},{}
        self.meal_type = d["meal_type"]
        cells = grid(self.body,3)
        labels = (("meal_date","Meal date · YYYY-MM-DD"),("meal_type","Meal type"),
                  ("booking_deadline","Deadline · YYYY-MM-DD HH:MM"),
                  ("serving_time","Serving time · HH:MM"),("service_end_time","Service end · HH:MM"),
                  ("grams","Grams per student"),("buffer_percentage","Extra buffer · %"),
                  ("special_instructions","Public instructions (optional)"),
                  ("dietary_information","Dietary info (optional)"),("admin_notes","Private notes (optional)"))
        for i,(key,label) in enumerate(labels):
            box = panel(cells)
            box.grid(row=i//3,column=i%3,columnspan=3 if i==9 else 1,sticky="nsew",padx=5,pady=3)
            line(box,label,NAVY,True,208)
            if key=="meal_type":
                holder = bar(box)
                self.fields[key] = pick(holder,self.meal_type,m.KINDS,self.choose)
            else:
                field = self.fields[key] = entry(box,d[key])
                field.pack(fill="x",padx=10,pady=3)
                if key=="meal_date":
                    field.bind("<FocusOut>",self.adjust_date)
            self.errors[key] = text(box,"",12,RED,wraplength=195)
            self.errors[key].pack(anchor="w",padx=10)
        self.old_day = d["meal_date"]
        self.food_box = ui.frame(self.body)
        self.food_box.pack(fill="x",padx=6,pady=6)
        self.foods = []
        self.draw_food(d["food_items"] or [""])
        row = bar(self.body)
        action(row,"Save Meal",lambda:self.save(False),"primary")
        action(row,"Save and Add Another",lambda:self.save(True),width=188)
        action(row,"Clear Form",lambda:self.leave(lambda:self.form(day,kind,record)))
        action(row,"Cancel",lambda:self.leave(self.listing))
        self.original = self.values()

    def put(self,key,value):
        field = self.fields[key]
        field.delete(0,"end")
        field.insert(0,str(value))

    def adjust_date(self,event):
        try:
            day = parse(self.fields["meal_date"].get())
            raw = self.fields["booking_deadline"].get()
            shifted = m.local(raw)+(day-parse(self.old_day))
            self.put("booking_deadline",shifted.isoformat(" ",timespec="minutes"))
            self.old_day = str(day)
        except (ValueError,OverflowError):
            pass

    def choose(self,kind):
        self.meal_type = kind
        if not self.record:
            try:
                day = parse(self.fields["meal_date"].get())
            except ValueError:
                return
            self.old_day = str(day)
            defaults = m.defaults(day,kind)
            for key in ("serving_time","service_end_time","booking_deadline","grams"):
                self.put(key,defaults[key])

    def values(self):
        return dict({k:v.get() for k,v in self.fields.items() if k!="meal_type"},
                    meal_type=self.meal_type,food_items=[v.get() for v in self.foods])

    def draw_food(self,items):
        for child in self.food_box.winfo_children():
            child.destroy()
        self.foods = []
        row = bar(self.food_box)
        action(row,"Add food item",lambda:self.move(None,0))
        self.errors["food_items"] = text(row,"",13,RED)
        self.errors["food_items"].pack(side="left")
        for i,item in enumerate(items):
            row = bar(self.food_box)
            field = entry(row,item)
            field.pack(side="left",fill="x",expand=True,padx=6)
            self.foods.append(field)
            for label,step in (("Up",-1),("Down",1),("Remove",0)):
                action(row,label,lambda i=i,s=step:self.move(i,s),width=80)

    def move(self,i,step):
        items = [f.get() for f in self.foods]
        if i is None:
            if len(items)>=50:
                return
            items.append("")
        elif not step:
            items.pop(i)
        elif 0<=i+step<len(items):
            items[i],items[i+step] = items[i+step],items[i]
        self.draw_food(items or [""])
        self.foods[-1].focus_set()

    def save(self,another):
        d = self.values()
        for error in self.errors.values():
            error.configure(text="")
        try:
            m.validate(d,m.now(self.app.auth))
        except m.Invalid as error:
            return self.invalid(error)
        def done(mid):
            self.day = parse(d["meal_date"])
            self.reset_filters()
            if another:
                i = m.KINDS.index(self.meal_type)+1
                self.form(self.day+(i//3)*m.DAY,m.KINDS[i%3])
                self.message("Meal saved.")
            else:
                self.listing("Meal saved.")
        mid = self.record["menu_id"] if self.record else None
        self.request(lambda a:m.save(a,d,mid),done,True)

    def invalid(self,error):
        self.message(str(error),RED)
        if self.view=="form":
            key = next(iter(error.errors))
            self.errors[key].configure(text=str(error))
            (self.foods[0] if key=="food_items" else self.fields[key]).focus_set()

    def copy(self,scope="Day",source=None,kind="Breakfast",target=None):
        self.start("copy","Copy menu","Week dates align to Monday")
        source = source or self.day
        target = target or source+(7 if scope=="Week" else 1)*m.DAY
        row = bar(self.body)
        action(row,"Yesterday to today",lambda:self.copy("Day",self.today()-m.DAY),width=175)
        action(row,"Previous week to current",lambda:self.copy("Week",self.today()-7*m.DAY),width=215)
        self.scope,self.copy_kind = scope,kind
        row = bar(self.body)
        pick(row,scope,("Meal","Day","Week"),lambda v:setattr(self,"scope",v))
        pick(row,kind,m.KINDS,lambda v:setattr(self,"copy_kind",v))
        line(self.body,"Meal type applies to single meals only. Cancelled sources become active copies.",wrap=620)
        row = bar(self.body)
        self.dates = []
        for label,value in (("From",source),("To",target)):
            text(row,label,14,NAVY,True).pack(side="left",padx=8)
            field = entry(row,value)
            field.pack(side="left")
            self.dates.append(field)
        row = bar(self.body)
        action(row,"Preview",self.preview,"primary")
        action(row,"Cancel",self.listing)

    def preview(self):
        try:
            args = (*[parse(f.get()) for f in self.dates],self.scope,self.copy_kind)
        except ValueError:
            return self.message("Use YYYY-MM-DD for both dates.",RED)
        self.request(lambda a:m.copy_menu(a,*args),lambda plan:self.review(args,plan))

    def review(self,args,plan):
        self.start("review","Copy preview",f"{len(plan)} source meals")
        self.message("Protected slots always stay unchanged. Only eligible conflicts can be replaced.",NAVY)
        row = bar(self.body)
        def commit(policy):
            def done(count):
                self.reset_filters()
                self.day,self.week = args[1],args[2]=="Week"
                self.listing(f"{count} meals copied.")
            self.confirm("Confirm menu copy?",policy+" existing eligible meals and create new slots.",
                         "Confirm "+policy,lambda:self.request(lambda a:m.copy_menu(a,*args,policy,plan),done,True),
                         policy=="Replace")
        action(row,"Skip existing",lambda:commit("Skip"),"primary")
        if any(mode=="Replaceable" for mode,_,_ in plan):
            action(row,"Replace eligible",lambda:commit("Replace"),"danger",160)
        action(row,"Back",lambda:self.copy(args[2],args[0],args[3],args[1]))
        action(row,"Cancel",self.listing)
        for mode,d,old in plan:
            box = panel(self.body)
            box.pack(fill="x",padx=6,pady=4)
            line(box,f"{d['meal_date']}    {d['meal_type']}    ·    {mode}",GREEN if mode=="New" else RED,True,620)
            if old:
                line(box,"Existing — "+" / ".join(m.items(old["food_items"])),wrap=620)
            line(box,"Incoming — "+" / ".join(d["food_items"]),INK,wrap=620)

