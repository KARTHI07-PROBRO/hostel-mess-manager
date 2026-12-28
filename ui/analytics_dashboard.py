"""Read-only analytics inside the existing admin shell."""
import logging
from threading import Event
import tkinter as tk

from modules import analytics as a, menu
from modules.password_manager import Denied
from ui import components as ui, chart_components as charts
from ui.dashboard import grid, panel, text, heading
from ui.food_menu import entry, pick
from ui.preparation import card, data_table
from ui.student_management import ManagedPage, action, bar
from ui.theme import NAVY, SLATE, GREEN, RED, WHITE


def clear(box):
    for child in box.winfo_children():
        child.destroy()


class Analytics(ManagedPage):
    permission = a.PAGE

    def __init__(self,app):
        super().__init__(app)
        self.view = "directory"
        self.filters = getattr(app,"report_filters",None) or a.DEFAULT
        self.tab = "Overview"
        self.last = None
        self.title = charts.TABS[self.tab][0]
        self.option = self.chart = self.data = self.cancel = None
        self.expanded = self.table = False
        self.page = 0
        self.top = ui.frame(self.body,radius=0)
        self.top.pack(fill="x",padx=6,pady=4)
        self.notice = text(self.top,"",14,NAVY,True,wraplength=635)
        self.notice.pack(anchor="w",padx=12,pady=4)
        self.filters_box = ui.frame(self.top,radius=0)
        self.filters_box.pack(fill="x")
        self.stats = ui.frame(self.body,radius=0)
        self.stats.configure(height=1)
        self.stats.pack(fill="x",padx=6)
        self.plot_box = card(self.body)
        self.tools = ui.frame(self.plot_box,radius=0)
        self.tools.pack(fill="x",padx=6,pady=4)
        self.caption = text(self.plot_box,"",13,SLATE,wraplength=630)
        self.caption.pack(anchor="w",padx=15)
        self.host = tk.Frame(self.plot_box,bg=WHITE,height=365)
        self.host.pack_propagate(False)
        self.extra = ui.frame(self.plot_box,radius=0)
        self.extra.configure(height=1)
        self.extra.pack(fill="x")
        self.bottom = ui.frame(self.body,radius=0)
        self.bottom.pack(fill="x",padx=6)
        self.controls()

    def stop(self):
        if self.cancel:
            self.cancel.set()
        super().stop()
        if self.chart:
            self.chart.close()
        self.chart = self.data = self.last = None

    def authorized(self):
        try:
            self.app.auth.authorize(self.permission)
            return True
        except Denied:
            self.app.login("Please sign in again.")
            return False

    def controls(self):
        clear(self.filters_box)
        row = bar(self.filters_box)
        for i,(selected,options,width) in enumerate(zip(self.filters,(a.PERIODS,a.MEALS,a.INTERVALS),(178,137,118))):
            pick(row,selected,options,lambda x,i=i:self.select(i,x),width)
        action(row,"Refresh",self.listing,width=86)
        action(row,"Reset filters",self.reset,"link",109)
        if self.filters[0]=="Custom date range":
            row = bar(self.filters_box)
            entries = []
            for title,val in zip(("From","To"),self.filters[3:]):
                text(row,title).pack(side="left",padx=6)
                field = entry(row,val,136)
                field.pack(side="left",padx=6)
                entries.append(field)
            action(row,"Apply dates",lambda:self.apply_dates(*(f.get() for f in entries)),"primary",125)
        links = bar(self.filters_box)
        for route in ("Smart Prediction","Feedback"):
            action(links,route,lambda page=route:self.app.navigate(page),width=160)
        tabs = grid(self.filters_box,3)
        for i,name in enumerate(charts.TABS):
            ui.button(tabs,name,lambda name=name:self.switch(name),
                      "active" if name==self.tab else "secondary",120,32).grid(
                      row=i//3,column=i%3,sticky="ew",padx=4,pady=3)

    def select(self,i,value):
        f = list(self.filters)
        f[i] = value
        if f[0]=="Custom date range" and not f[3]:
            today = menu.now(self.app.auth).date()
            f[3:] = [str(today-a.DAY*6),str(today)]
        self.filters = tuple(f)
        self.controls()
        self.listing()

    def apply_dates(self,first,last):
        try:
            a.period(menu.now(self.app.auth).date(),"Custom date range",first,last)
        except Denied as err:
            return self.message(f"{err} Showing the previous selection.",RED)
        self.filters = (*self.filters[:3],first,last)
        self.listing()

    def reset(self):
        self.filters = a.DEFAULT
        self.tab,self.title,self.option = "Overview","Waste by period",None
        self.expanded = self.table = False
        self.controls()
        self.listing()

    def listing(self):
        if self.app.dialog or self.app.busy:
            return
        if self.cancel:
            self.cancel.set()
        self.cancel = cancel = Event()
        selection = self.app.report_filters = self.filters
        self.data = None
        self.page = 0
        self.app.layout.canvas.yview_moveto(0)
        self.message("Loading analytics…",SLATE)
        self.host.pack_forget()
        self.plot_box.pack_forget()
        self.stats.pack_forget()
        self.bottom.pack_forget()
        self.request(lambda auth:a.report(auth,selection,cancel.is_set),self.loaded)

    def loaded(self,data):
        if not data:
            return
        self.data = data
        self.render()

    def switch(self,name):
        if not self.authorized() or name==self.tab:
            return
        self.tab = name
        self.controls()
        self.choose(charts.TABS[name][0])

    def choose(self,title):
        self.title,self.option,self.table,self.page = title,None,False,0
        self.render()

    def metric(self,option):
        self.option = option
        self.page = 0
        self.render()

    def toggle(self,key):
        setattr(self,key,not getattr(self,key))
        self.page = 0
        self.render()
        self.app.layout.canvas.yview_moveto(0)

    def cards(self,d):
        box = grid(self.stats,3)
        for i,(key,title) in enumerate((("food","Total prepared"),("waste","Measured waste"),
            ("percent","Aggregate waste"),("loss","Estimated loss"),("attendance","Finalized attendance"),
            ("delta","Preparation variance"))):
            tile = panel(box)
            tile.grid(row=i//3,column=i%3,sticky="nsew",padx=4,pady=4)
            text(tile,title,13,SLATE,True).pack(anchor="w",padx=13,pady=(6,0))
            val = charts.value("percent" if key=="attendance" else key,d[key])
            text(tile,val,19 if len(val)<15 else 15,NAVY,True,wraplength=180).pack(anchor="w",padx=13,pady=(1,6))

    def render(self):
        if not self.data or not self.authorized():
            return
        self.bottom.pack(fill="x",padx=6)
        self.plot_box.pack(fill="x",padx=6,pady=5,before=self.bottom)
        data = self.data
        d = data["total"]
        state = "Partial" if d["pending"] else "Measured" if d["measured"] else "No measurements"
        self.message(f"{data['first']} – {data['last']}    ·    {data['meal']}    ·    {data['interval']}    |    "
                     f"{state}   {d['measured']} / {d['pending']+d['measured']}",NAVY)
        signature = (self.tab,self.title,self.option,self.table,self.expanded,self.page)
        if self.last and self.last==(signature,data) and self.chart and not self.table:
            if not self.expanded and self.tab=="Overview":
                self.stats.pack(fill="x",padx=6,before=self.plot_box)
            self.host.pack(fill="x",padx=7,before=self.extra)
            self.chart.hide()
            self.chart.zoom()
            return
        self.last = (signature,data)
        self.stats.pack_forget()
        for box in (self.tools,self.stats,self.extra,self.bottom):
            clear(box)
        if self.expanded:
            self.filters_box.pack_forget()
        else:
            self.filters_box.pack(fill="x")
            if self.tab=="Overview":
                self.stats.pack(fill="x",padx=6,before=self.plot_box)
                self.cards(d)
        row = bar(self.tools)
        choices = charts.TABS[self.tab]
        if len(choices)>1:
            pick(row,self.title,choices,self.choose,196)
        else:
            text(row,self.title,16,NAVY,True).pack(side="left",padx=6)
        if self.title in charts.OPTIONS:
            options = charts.OPTIONS[self.title]
            self.option = self.option or next(iter(options))
            pick(row,self.option,options,self.metric,180)
        action(row,"Restore" if self.expanded else "Expand",lambda:self.toggle("expanded"),width=90)
        action(row,"Chart" if self.table else "View Data",lambda:self.toggle("table"),"primary",104)
        m = charts.model(data,self.title,self.option)
        self.caption.configure(text=charts.note(m) if d["services"] else "No matching records for these filters.")
        if self.table:
            self.host.pack_forget()
            self.show_data(m)
        else:
            self.host.configure(height=max(500 if self.expanded else 328,46*len(m["rows"])+95
                                           if self.title=="Reported reasons" else 0))
            self.host.pack(fill="x",padx=7,before=self.extra)
            try:
                if not self.chart:
                    self.chart = charts.Chart(self.host,self.root.typeface)
                self.chart.draw(m)
            except Exception:
                logging.exception("Unable to draw analytics")
                self.host.pack_forget()
                self.caption.configure(text="Chart unavailable. Refresh to retry or choose View Data.")
                if self.chart:
                    self.chart.close()
                    self.chart = None
                action(bar(self.extra),"Retry",self.render)
                return
            row = bar(self.extra)
            action(row,"Zoom in",lambda:self.chart.zoom(.7),width=90)
            action(row,"Reset zoom",lambda:self.chart.zoom(),width=114)
            text(row,"Hover for values   ·   * Partial waste coverage",13,SLATE).pack(side="left",padx=6)
        self.insights()

    def show_data(self,m):
        count = len(m["rows"])
        if not count:
            text(self.extra,"No matching records.").pack(pady=10)
            return
        self.page = min(self.page,(count-1)//8)
        start = self.page*8
        rows = []
        for i in range(start,min(start+8,count)):
            label,pairs,coverage = charts.details(m,i)
            rows.append([label,*[charts.value(k,m["rows"][i][k]) for k in m["keys"]],coverage])
        n = len(m["keys"])
        data_table(self.extra,["Group",*[charts.LABELS[k] for k in m["keys"]],"Coverage"],
                   rows,[148,*([330//n]*n),155],set(range(1,n+1)))
        row = bar(self.extra)
        if start:
            action(row,"Previous",lambda:self.turn(-1))
        text(row,f" {start+1}–{start+len(rows)} of {count}  ").pack(side="left")
        if start+8<count:
            action(row,"Next",lambda:self.turn(1))

    def turn(self,amount):
        self.page += amount
        self.render()

    def insights(self):
        data = self.data
        d = data["total"]
        heading(self.bottom,"Insights",f"{data['first']} – {data['last']}")
        items = []
        for title,source,key,high in (("Highest waste rate","meals","percent",True),
            ("Lowest waste rate","meals","percent",False),("Highest loss","series","loss",True),
            ("Most reported","reasons","measured",True)):
            groups = data[source]
            names = a.extremes(groups,key,high)
            if names:
                group = ", ".join(map(str,names[:3]))+(f" and {len(names)-3} more" if len(names)>3 else "")
                items.append(f"{title}   ·   {group}   ·   {charts.value(key,groups[names[0]][key])}")
        diff = data["change"]
        items.append("Comparison Unavailable · Complete both equal-length periods to compare waste rates."
                     if diff is None else f"Waste rate change from preceding equal period   {diff:+.3f} percentage points")
        items.append(f"{d['status']}   ·   Preparation variance {charts.value('variance',d['variance'])}"
                     f"   ·   No-show rate {charts.value('percent',d['noshow'])}")
        for s in items:
            text(self.bottom,s,14,SLATE,wraplength=620).pack(anchor="w",padx=15,pady=4)

