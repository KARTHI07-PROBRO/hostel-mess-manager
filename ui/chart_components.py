"""A single chart model supplies the figure, hover text and paged data view."""
from calendar import day_name
import math
import textwrap
import tkinter as tk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.collections import PolyCollection
from matplotlib.ticker import FuncFormatter, MaxNLocator

import config
from modules import analytics as a, estimation as e, menu
from ui.theme import GREEN,NAVY,SUCCESS,WHITE,AMBER,RED,INK,SLATE,LINE

TABS = {"Overview":("Waste by period","Food utilization"),
        "Food Wastage":("Waste by period","Waste rate","Prepared vs wasted","Food utilization","Meal comparison"),
        "Attendance":("Bookings vs attendance",),
        "Financial Analysis":("Estimated loss",),
        "Preparation Analysis":("Preparation","Variance"),
        "Wastage Patterns":("Weekday heatmap","Reported reasons","Meal comparison")}
OPTIONS = {"Meal comparison":{"Waste (kg)":"waste","Waste (%)":"percent","Grams per attendee":"per","Estimated loss":"loss"},
           "Reported reasons":{"Incidents":"measured","Waste (kg)":"waste","Estimated loss":"loss"},
           "Estimated loss":{"Period loss":"loss","Cumulative loss":"running"}}
LABELS = {"food":"Prepared","matched":"Measured base","waste":"Waste","percent":"Waste rate",
          "loss":"Estimated loss","running":"Cumulative loss","present":"Present","absent":"Absent",
          "confirmed":"Confirmed","target":"Recommended","delta":"Variance","left":"Non-wasted",
          "measured":"Incidents","per":"Per attendee","variance":"Variance %","status":"Target status"}
COLORS = {"Low":SUCCESS,"Moderate":AMBER,"High":RED,"Unrecorded":LINE,"N/A":LINE}
MONEY = ("loss","running")


def unit(key):
    if key in MONEY:
        return "₹"
    if key in ("variance","percent"):
        return "%"
    if key in ("confirmed","present","absent"):
        return "Bookings"
    return {"per":"g / attendee","measured":"Incidents"}.get(key,"kg")


def value(key,x):
    if x is None:
        return "N/A"
    if key in MONEY:
        return e.money(x)
    if key=="status":
        return x
    return e.fmt(x,{"kg":" kg","%":"%","g / attendee":" g"}.get(unit(key),""))


def currency(x,pos=None):
    result = e.money(round(x*100))
    return result.removesuffix(".00")


def model(data,title,option=None):
    source = data["series"]
    keys = {"Waste by period":["waste"],"Waste rate":["percent"],
            "Prepared vs wasted":["matched","waste"],"Food utilization":["left","waste"],
            "Bookings vs attendance":["confirmed","present","absent"],
            "Preparation":["target","food"],"Variance":["delta","variance","status"],
            "Weekday heatmap":["percent"]}.get(title)
    if title in OPTIONS:
        options = OPTIONS[title]
        keys = [options[option or next(iter(options))]]
    if title=="Meal comparison":
        source = data["meals"]
    elif title=="Reported reasons":
        key = keys[0]
        source = dict(sorted(data["reasons"].items(),key=lambda item:
                            -1 if item[1][key] is None else item[1][key],reverse=True))
    elif title=="Food utilization":
        source = {"Selection":data["total"]}
    elif title=="Weekday heatmap":
        source = {day_name[i]+" · "+k:d for (i,k),d in data["heat"].items()}
    rows = list(source.values())
    labels = [str(k) for k in source]
    if source is data["series"]:
        labels = [f"{max(day,data['first'])} – {min(data['last'],other-a.DAY)}"
                  if data["interval"]!="Daily" else str(day)
                  for day,other in zip(source,list(source)[1:]+[data["last"]+a.DAY])]
    short = [k.strftime("%b %y" if data["interval"]=="Monthly" else "%d %b\n%Y")
             for k in source] if source is data["series"] else labels
    return dict(title=title,keys=keys,rows=rows,labels=labels,short=short,
                range=f"{data['first']} – {data['last']}",total=data["total"])


def details(m,i):
    if m.get("insight"):
        row=m["rows"][i]
        return row[0],[f"{k}  {x:.2f}" for k,x in zip(m["keys"],row[1:])],m["unit"]
    d = m["rows"][i]
    pairs = [LABELS[k]+"  "+value(k,d[k]) for k in m["keys"]]
    if m["title"]=="Food utilization" and d["percent"] is not None:
        pairs += ["Waste share  "+value("percent",d["percent"])]
    if m["title"]=="Bookings vs attendance":
        coverage = f"{d['closed']} / {d['bookings']} finalized · {d['open']} pending"
    elif m["title"] in ("Preparation","Variance"):
        coverage = f"{d['measured']+d['pending']} preparations · {d['reconstructed']} reconstructed"
    else:
        coverage = f"{d['measured']} / {d['measured']+d['pending']} measured"
        if m["keys"][0] in MONEY:
            coverage += f" · {d['priced']} priced"
    return m["labels"][i],pairs,coverage


def note(m):
    d = m["total"]
    title = m["title"]
    if title=="Bookings vs attendance":
        return (f"{d['closed']} / {d['bookings']} finalized   ·   {d['open']} pending   ·   "
                f"Attendance {value('percent',d['attendance'])}   ·   No-show {value('percent',d['noshow'])}")
    if title in ("Preparation","Variance"):
        return f"{d['reconstructed']} reconstructed estimates   ·   Target tolerance ±{config.PREPARATION_TOLERANCE}%   ·   Variance is separate from waste."
    if title=="Estimated loss":
        return f"{d['priced']} of {d['measured']} measured meals priced   ·   Historical cost per kg"
    if title=="Reported reasons":
        return "Reported observations only. The categories do not establish a cause."
    if title=="Waste rate":
        rates = [r["percent"] for r in m["rows"] if r["percent"] is not None]
        if rates:
            return f"Low {value('percent',min(rates))}   ·   High {value('percent',max(rates))}   ·   Gaps indicate missing ratios."
    if title=="Weekday heatmap":
        return (f"Low < {config.WASTE_LOW}%   ·   Moderate {config.WASTE_LOW}–{config.WASTE_HIGH}%"
                f"   ·   High > {config.WASTE_HIGH}%   ·   Grey N/A")
    return f"Measured preparation   {value('matched',d['matched'])}   ·   Pending measurements   {d['pending']}"


def coordinates(m,key):
    return [math.nan if r[key] is None else float(r[key])/(100 if key in MONEY else 1) for r in m["rows"]]


def bars(ax,xs,ys,width,color,label=None):
    # Batch long daily series to avoid thousands of individual Tk draw objects.
    if len(xs)<=100:
        ax.bar(xs,ys,width=width,color=color,label=label)
        return
    half = width/2
    shapes = [[(x-half,0),(x-half,y),(x+half,y),(x+half,0)]
              for x,y in zip(xs,ys) if math.isfinite(y)]
    ax.add_collection(PolyCollection(shapes,facecolors=color,edgecolors="none",label=label))
    ax.autoscale_view()


def plot(fig,m,family="DejaVu Sans"):
    if m.get("insight"):
        from ui.insight_charts import plot as extended_plot
        return extended_plot(fig,m,family)
    fig.clear()
    ax = fig.add_subplot()
    ax.set_facecolor(WHITE)
    fig.subplots_adjust(left=.14,right=.965,top=.84,bottom=.21)
    title,keys,rows = m["title"],m["keys"],m["rows"]
    key = keys[0]
    n = len(rows)
    xs = list(range(n))
    ys = coordinates(m,key)
    available = [y for y in ys if math.isfinite(y)]
    font = dict(fontfamily=family,color=INK,fontsize=10)
    ax.tick_params(axis="both",length=0,pad=7,labelsize=9,colors=INK)
    ax.spines[:].set_visible(False)
    if title=="Weekday heatmap":
        fig.subplots_adjust(left=.18,right=.96,top=.96,bottom=.13)
        ax.set_xticks(range(3),menu.KINDS)
        ax.set_yticks(range(7),list(day_name))
        ax.set(xlim=(-.5,2.5),ylim=(6.5,-.5))
        for i,r in enumerate(rows):
            y,x = divmod(i,3)
            fill = COLORS[r["severity"]]
            ax.bar(x,1,bottom=y-.5,width=1,color=fill,edgecolor=WHITE,linewidth=2)
            ax.text(x,y,value("percent",r["percent"]),ha="center",va="center",
                    color=WHITE if fill in (RED,SUCCESS) else INK,fontfamily=family,fontsize=10,weight="bold")
    elif not available or title=="Food utilization" and not m["total"]["matched"]:
        ax.set_axis_off()
        msg = ("Attendance has not been finalized." if key=="confirmed" else
               "Record food preparation to generate this analysis." if key in ("delta","target") else
               "No financial cost information for this period." if key in MONEY else
               "No finalized attendee denominator available." if key=="per" else
               "No positive measured preparation for this ratio." if m["total"]["measured"] else
               "No waste measurements available for this period.")
        ax.text(.5,.5,msg,ha="center",va="center",transform=ax.transAxes,**font)
    elif title=="Food utilization":
        fig.subplots_adjust(left=.03,right=.97,top=.95,bottom=.15)
        d = m["total"]
        ax.pie([float(d[k]) for k in keys],colors=[SUCCESS,RED],startangle=90,
               wedgeprops=dict(width=.29,edgecolor=WHITE))
        ax.text(0,0,value("matched",d["matched"])+"\nmeasured base",ha="center",va="center",**font)
        labels = [f"{LABELS[k]}   {value(k,d[k])}   ({value('percent',v)})"
                  for k,v in zip(keys,(100-d["percent"],d["percent"]))]
        ax.legend(labels,ncol=2,loc="upper center",bbox_to_anchor=(.5,.03),frameon=False,
                  labelcolor=INK,prop={"family":family,"size":9})
    else:
        horizontal = title=="Reported reasons"
        ax.set_axisbelow(True)
        ax.grid(axis="x" if horizontal else "y",color=LINE,linewidth=.8)
        if horizontal:
            fig.subplots_adjust(left=.36,top=.96,bottom=.16)
            ax.barh(xs,ys,color=GREEN,height=.6)
            ax.set_yticks(xs,["\n".join(textwrap.wrap(s,25)) for s in m["labels"]])
            ax.invert_yaxis()
            ax.set_xlim(left=0,right=max(available) or 1)
            ax.set_xlabel(unit(key),**font)
        else:
            compared = title in ("Prepared vs wasted","Bookings vs attendance")
            if title in ("Preparation","Estimated loss","Waste rate","Variance"):
                for k,color in zip(keys[:1] if title=="Variance" else keys,(NAVY,SUCCESS)):
                    ax.plot(xs,coordinates(m,k),color=color,marker="o",ms=5 if n<=35 else 2,
                            lw=2,label=LABELS[k])
                if title=="Waste rate":
                    for limit,color in ((config.WASTE_LOW,SUCCESS),(config.WASTE_HIGH,RED)):
                        ax.axhline(limit,color=color,ls="--",lw=1.3,label=f"{limit}% threshold")
                if title=="Variance":
                    ax.axhline(0,color=SLATE,lw=1)
            elif compared:
                width = .76/len(keys)
                for j,(k,color) in enumerate(zip(keys,(NAVY,RED) if len(keys)==2 else (NAVY,SUCCESS,AMBER))):
                    bars(ax,[x+(j-(len(keys)-1)/2)*width for x in xs],coordinates(m,k),width,
                           color=color,label=LABELS[k])
            else:
                bars(ax,xs,ys,color=GREEN,width=.62)
                if title=="Waste by period":
                    average = sum(available)/len(available)
                    ax.axhline(average,color=NAVY,ls="--",lw=1.4,label=f"Mean of measured periods   {average:.3f} kg")
                if n<=8:
                    for x,y in enumerate(ys):
                        if math.isfinite(y):
                            ax.annotate(value(key,rows[x][key]),(x,y),xytext=(0,6),textcoords="offset points",
                                        ha="center",color=NAVY,fontfamily=family,fontsize=9,
                                        bbox=dict(facecolor=WHITE,edgecolor=WHITE,pad=0.5))
            if title!="Variance":
                ax.set_ylim(bottom=0,top=max(ax.get_ylim()[1]*1.18,0.001))
            ax.set_xlim(-.55,n-.45)
            step = max(1,math.ceil(n/7))
            ticks = xs[::step]
            labels = []
            for i in ticks:
                label = m["short"][i]
                if title=="Meal comparison":
                    label += f"\n{rows[i]['measured']} measured"
                elif rows[i]["pending"] and title not in ("Bookings vs attendance","Preparation","Variance"):
                    label += " *"
                labels.append(label)
            ax.set_xticks(ticks,labels)
            ax.set_ylabel(unit(key),**font)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(ncol=3,loc="lower center",bbox_to_anchor=(.5,1.01),frameon=False,
                          labelcolor=INK,prop={"family":family,"size":9})
        axis = ax.xaxis if horizontal else ax.yaxis
        axis.set_major_locator(MaxNLocator(5,integer=unit(key) in ("Bookings","Incidents")))
        if key in MONEY:
            axis.set_major_formatter(FuncFormatter(currency))
    for tick in ax.get_xticklabels()+ax.get_yticklabels():
        tick.set_fontfamily(["Nirmala UI",family] if any("\u0b80"<=c<="\u0bff" for c in tick.get_text()) else family)
    return ax


class Chart:
    def __init__(self,parent,family):
        self.family = family
        self.fig = Figure(figsize=(6,3),dpi=110,facecolor=WHITE)
        root = parent.winfo_toplevel()
        # TkAgg also installs callbacks on the top-level window.
        before = set(root._tclCommands or ())
        self.canvas = FigureCanvasTkAgg(self.fig,master=parent)
        self.widget = self.canvas.get_tk_widget()
        self.widget.pack(fill="both",expand=True)
        added = set(root._tclCommands or ())-before
        self.bindings = [(event,fn) for event in ("<MouseWheel>","<Destroy>")
                         for fn in added if fn in root.bind(event)]
        self.tip = tk.Label(self.widget,bg=NAVY,fg=WHITE,font=(family,10),padx=10,pady=7,
                            justify="left",wraplength=370)
        self.events = [self.canvas.mpl_connect("motion_notify_event",self.hover),
                       self.canvas.mpl_connect("figure_leave_event",self.hide)]
        self.m = None

    def draw(self,m):
        self.hide()
        self.m = m
        self.ax = plot(self.fig,m,self.family)
        self.limits = self.ax.get_xlim(),self.ax.get_ylim()
        self.canvas.draw()

    def hide(self,event=None):
        self.tip.place_forget()

    def hover(self,event):
        self.hide()
        if not self.m or event.inaxes is not self.ax or not self.m["rows"]:
            return
        title = self.m["title"]
        index = round(event.xdata)
        if title=="Food utilization":
            index = 0
        if title in ("Reported reasons","Reported categories"):
            index = round(event.ydata)
        if title=="Weekday heatmap":
            index += 3*round(event.ydata)
        if not 0<=index<len(self.m["rows"]):
            return
        label,pairs,coverage = details(self.m,index)
        self.tip.configure(text="\n".join([label,self.m["range"],*pairs,coverage]))
        width,height = self.widget.winfo_width(),self.widget.winfo_height()
        self.tip.place(x=max(0,min(event.x+12,width-self.tip.winfo_reqwidth()-3)),
                       y=max(0,min(height-event.y+10,height-self.tip.winfo_reqheight()-3)))

    def zoom(self,factor=1):
        self.hide()
        for original,get,setter in zip(self.limits,(self.ax.get_xlim,self.ax.get_ylim),
                                        (self.ax.set_xlim,self.ax.set_ylim)):
            lo,hi = get()
            if factor==1:
                setter(original)
            elif abs(hi-lo)>.5:
                center = (lo+hi)/2
                setter(center+(lo-center)*factor,center+(hi-center)*factor)
        self.canvas.draw_idle()

    def close(self):
        for cid in self.events:
            self.canvas.mpl_disconnect(cid)
        self.events.clear()
        root = self.widget.winfo_toplevel()
        for event,fn in self.bindings:
            root.unbind(event,fn)
        if self.canvas._idle_draw_id:
            self.widget.after_cancel(self.canvas._idle_draw_id)
        self.widget.destroy()
        self.fig.clear()
        self.m = self.canvas = self.fig = self.ax = None

