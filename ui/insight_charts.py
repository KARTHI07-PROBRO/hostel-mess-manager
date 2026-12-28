"""Stage 12 sparse charts, using the Stage 10 Tk canvas and callbacks."""
import tkinter as tk
from math import ceil
from modules import model_evaluation as models
from ui import chart_components as charts
from ui.theme import NAVY,GREEN,RED,SLATE,LINE,WHITE,AMBER,SUCCESS
from ui.student_management import ManagedPage,action,bar
from ui.food_menu import pick
from ui.report_center import line
from ui.preparation import card,data_table
from ui.dashboard import grid,metric

PLOTS=("Actual vs predicted","Model MAE","Food comparison","Prediction error","Historical no-shows")
REVIEWS=("Rating distribution","Satisfaction by meal","Satisfaction trend","Reported categories")


def fmt(x,suffix=""):
    return "N/A" if x is None else f"{x:.2f}".rstrip("0").rstrip(".")+suffix


def series(d,title):
    if title in PLOTS:
        method=d["method"]
        trials=[(r,g[method]) for r,g in d["trials"] if method in g]
        if title==PLOTS[0]:
            return "Students",("Actual",method),[(r.day,r.actual,v) for r,v in trials]
        if title==PLOTS[1]:
            return "MAE (students)",("MAE",),[(k,v["mae"]) for k,v in d["scores"].items()]
        if title==PLOTS[2]:
            return "Food (kg)",("Booking","Forecast"),[(k,float(d["values"]["target"]),float(v)) for k,v in d.get("amounts",{}).items()]
        if title==PLOTS[3]:
            return "Error (students)",("Forecast minus actual",),[(r.day,v-r.actual) for r,v in trials]
        return "Absences (%)",("No-show %",),[(r.day,100*models.no_show([r])) for r in d["past"] if r.bookings]
    if title==REVIEWS[0]:
        return "Responses",("Count",),[(str(i),d["stars"][i]) for i in range(1,6)] if d["n"] else []
    if title==REVIEWS[1]:
        return "Mean stars",("Mean",),[(f"{k} (n={n})",v) for k,(n,v) in d["meals"].items()]
    if title==REVIEWS[2]:
        return "Mean stars",("Mean",),[(f"{k} (n={n})",v) for k,(n,v) in d["trend"].items()]
    return "Responses",("Count",),d["categories"].most_common()


def plot(fig,m,family):
    fig.clear()
    ax=fig.add_subplot()
    title,rows=m["title"],m["rows"]
    horizontal=title==REVIEWS[3]
    fig.subplots_adjust(left=.32 if horizontal else .12,right=.96,bottom=.25,top=.84)
    if not rows:
        ax.text(.5,.5,"No comparable observations",ha="center",color=SLATE)
        ax.set_axis_off()
        return ax
    xs=list(range(len(rows)))
    ax.set_axisbelow(True)
    ax.grid(axis="x" if horizontal else "y",color=LINE)
    ax.spines[["right","top"]].set_visible(False)
    ax.spines[["bottom","left"]].set_color(SLATE)
    ax.tick_params(colors=SLATE,labelsize=9)
    if horizontal:
        ax.barh(xs,[r[1] for r in rows],color=NAVY)
        ax.set_yticks(xs,[r[0] for r in rows])
        ax.set_xlabel(m["unit"],color=NAVY)
        ax.invert_yaxis()
        return ax
    for j,label in enumerate(m["keys"]):
        values=[row[j+1] for row in rows]
        color=(NAVY,GREEN)[j]
        if title in (PLOTS[0],PLOTS[3],PLOTS[4],REVIEWS[2]):
            ax.plot(xs,values,color=color,marker="o" if len(xs)<50 else None,ms=4,label=label)
        else:
            if title==REVIEWS[0]:
                color=[RED,RED,AMBER,SUCCESS,SUCCESS]
            two=len(m["keys"])==2
            ax.bar([i+(j-.5)*.38 if two else i for i in xs],values,width=.37 if two else .58,color=color,label=label)
    if title==PLOTS[3]:
        ax.axhline(0,color=RED,ls="--")
    else:
        ax.set_ylim(bottom=0)
    if title in REVIEWS[1:3]:
        ax.set_ylim(0,5)
    ticks=xs[::max(1,ceil(len(xs)/6))]
    labels=[rows[i][0] for i in ticks]
    if title in (PLOTS[0],PLOTS[3],PLOTS[4],REVIEWS[2]):
        labels=[x[:10] for x in labels]
    else:
        labels=[x.replace(" ","\n",1) for x in labels]
    ax.set_xticks(ticks,labels,rotation=15 if len(ticks)>5 else 0)
    ax.set_ylabel(m["unit"],color=NAVY)
    if title==REVIEWS[0]:
        ax.set_xlabel("Stars",color=NAVY)
    if title!=REVIEWS[0]:
        ax.legend(loc="lower center",bbox_to_anchor=(.5,1),ncol=2,frameon=False,labelcolor=NAVY)
    return ax


class Insights(ManagedPage):
    chart=None
    expanded=False

    def stop(self):
        if self.chart:
            self.chart.close()
            self.chart=None
        super().stop()

    def cards(self,values):
        box=grid(self.body,3)
        for i,(title,v,note) in enumerate(values):
            metric(box,i,3,title,v,note,"Analytics",RED if title=="Low ratings" else GREEN)

    def show_graph(self,title,table=False,page=0):
        self.clear("directory")
        self.notice=line(self.body,title,NAVY,True,18)
        row=bar(self.body)
        pick(row,title,self.plots,self.show_graph,235)
        action(row,"Chart" if table else "Data table",lambda:self.show_graph(title,not table),width=105)
        def resize():
            self.expanded=not self.expanded
            self.show_graph(title)
        action(row,"Restore" if self.expanded else "Expand",resize,width=95)
        action(row,"Overview",self.overview,width=100)
        unit,keys,rows=series(self.data,title)
        if title in REVIEWS:
            note=f"{self.data['n']} responses   ·   {self.data['eligible']} eligible visits"
        else:
            note=f"{self.data['kind']}   ·   {self.data['method']}   ·   {len(self.data['trials'])} historical test meals"
            if title==PLOTS[2]:
                note+="   ·   One target meal"
            elif title==PLOTS[4]:
                note=f"{len(rows)} comparable finalized meals"
            elif title in (PLOTS[0],PLOTS[3]):
                note=f"{self.data['kind']}   ·   {self.data['method']}   ·   {len(rows)} historical tests"
        line(self.body,note,SLATE)
        if table:
            nav=bar(self.body)
            if page:
                action(nav,"Previous",lambda:self.show_graph(title,True,page-1))
            if (page+1)*12<len(rows):
                action(nav,"Next",lambda:self.show_graph(title,True,page+1))
            data_table(self.body,["Observation",*keys],[[r[0],*map(fmt,r[1:])] for r in rows[page*12:page*12+12]],
                       [205]+[165]*len(keys),tuple(range(1,len(keys)+1)))
            return
        host=tk.Frame(card(self.body),bg=WHITE,height=550 if self.expanded else 360)
        host.pack(fill="x",padx=6,pady=5)
        host.pack_propagate(False)
        self.chart=charts.Chart(host,self.root.typeface)
        self.chart.draw(dict(insight=True,title=title,rows=rows,keys=keys,unit=unit,range=note))
        line(self.body,"Move over the chart for values. The data table lists the plotted observations.")

