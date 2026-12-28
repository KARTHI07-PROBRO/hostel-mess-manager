"""Advisory demand planning inside the shared administrator shell."""
from modules import prediction as p,model_evaluation as m,menu
from ui.insight_charts import Insights,PLOTS,fmt
from ui.report_center import line
from ui.student_management import action,bar
from ui.preparation import card,data_table
from ui.food_menu import entry,pick
from ui.theme import AMBER,INK,NAVY,SLATE,RED,GREEN,SUCCESS


class Prediction(Insights):
    permission=p.PAGE
    plots=PLOTS

    def __init__(self,app):
        super().__init__(app)
        self.day,self.kind=getattr(app,"forecast_selection",None) or (menu.now(app.auth).date()+menu.DAY,"Breakfast")
        app.forecast_selection=None
        self.window=7
        self.method=m.METHODS[3]
        self.date_field=None

    def listing(self,save=False):
        if self.app.busy or self.app.dialog:
            return
        if self.date_field and self.date_field.winfo_exists():
            self.day=self.date_field.get().strip()
        self.clear("directory")
        if hasattr(self,"data"):
            del self.data
        self.notice=line(self.body,"Checking comparable meals and historical cutoffs…",NAVY,True)
        self.controls()
        args=self.day,self.kind,self.window,self.method,save
        def ready(data):
            self.data=data
            self.overview()
        self.request(lambda auth:p.dashboard(auth,*args),ready,True)

    def controls(self):
        row=bar(self.body)
        self.date_field=entry(row,self.day,137)
        self.date_field.pack(side="left",padx=(0,7))
        pick(row,self.kind,menu.KINDS,lambda x:self.select("kind",x),119)
        pick(row,f"Last {self.window}",tuple(f"Last {i}" for i in m.WINDOWS),
             lambda x:self.select("window",int(x.split()[1])),100)
        pick(row,self.method,m.METHODS,lambda x:self.select("method",x),196)
        row=bar(self.body)
        action(row,"Generate Prediction",lambda:self.listing(True),"primary",185)
        action(row,"Refresh",self.listing,width=90)
        if hasattr(self,"data"):
            action(row,"Prediction History",self.history,width=164)
            action(row,"Model Performance",self.performance,width=172)

    def select(self,key,value):
        if not self.app.busy:
            setattr(self,key,value)
            self.listing()

    def overview(self):
        self.clear("directory")
        d=self.data
        self.day,self.kind,self.method,self.window=(d[k] for k in ("day","kind","method","window"))
        tag="DEMO DATA   ·   " if self.app.demo else ""
        status="Prediction saved" if d["saved"] else "Preview"
        self.notice=line(self.body,f"{tag}{status}   /   {d['count']} comparable meals   /   {d['phase'] or 'No target'}",
                         SUCCESS if d["saved"] else NAVY,True)
        self.controls()
        v=d.get("values",{})
        score=d["scores"].get(d["method"],{})
        forecast=d["forecast"]
        rate=d.get("rate")
        food=d.get("amounts",{}).get(d["method"])
        self.cards([("Confirmed bookings",fmt(v.get("count")),d.get("source","Unavailable")),
                    ("Predicted attendance",fmt(forecast),"Advisory • students"),
                    ("No-show rate",fmt(None if rate is None else rate*100,"%"),f"{len(d['past'])} meals"),
                    ("Booking estimate",fmt(v.get("target")," kg"),"Operational default"),
                    ("Forecast quantity",fmt(food," kg"),"Review required"),
                    ("Historical MAE",fmt(score.get("mae")),f"{score.get('n',0)} tests • students")])
        box=card(self.body)
        message=line(box,d["notice"],NAVY,True)
        if forecast is None:
            message.configure(fg_color=AMBER,text_color=INK,corner_radius=5)
        if food is not None and food<v["target"]:
            line(box,"Shortfall risk. This forecast is below the booking estimate. Keep confirmed portions covered.",RED,True)
        if v:
            line(box," • ".join(d["meal"]["food_items"])+f"   /   {v['grams']:g} g   /   {v['buffer']:g}% buffer")
        row=bar(self.body)
        action(row,"View Calculation",self.calculation,width=155)
        action(row,"Charts",lambda:self.show_graph(PLOTS[0]),width=105)
        action(row,"Food comparison",lambda:self.show_graph(PLOTS[2]),width=163)
        action(row,"Food Estimation",lambda:self.app.navigate("Food Estimation"),width=150)
        if v:
            amounts=d["amounts"]
            items=[("Full eligible enrolment",v["full"]),("Booking default",v["target"]),
                   ("Historical average",amounts.get(m.METHODS[1])),("Selected forecast",food),
                   ("Recorded preparation",v["actual"])]
            data_table(self.body,["Basis","Food (kg)","Difference vs bookings (kg)"],
                [[key,"N/A" if x is None else f"{x:.3f}","N/A" if x is None else f"{x-v['target']:+.3f}"] for key,x in items],
                [215,135,215],(1,2))
            line(self.body,"Differences are estimates, not measured savings. Only Food Estimation records preparation.")

    def section(self,label):
        self.clear("directory")
        self.notice=line(self.body,label+"   ·   "+self.kind,NAVY,True,18)
        row=bar(self.body)
        action(row,"Overview",self.overview)
        action(row,"Charts",lambda:self.show_graph(PLOTS[0]))
        return row

    def calculation(self):
        self.section("View Calculation")
        d=self.data
        past=d["past"]
        if not past:
            return line(self.body,"No comparable meals available.")
        box=card(self.body)
        total=sum(r.actual for r in past)
        weights=m.weights(len(past))
        numerator=sum(w*r.actual for r,w in zip(past,weights))
        booked=sum(r.bookings for r in past)
        line(box,f"History before {d['asof']:%Y-%m-%d %H:%M}   ·   {len(past)} meals   ·   Range {min(r.actual for r in past)} to {max(r.actual for r in past)}",NAVY,True)
        line(box,f"Simple average gives each meal equal weight. {total} ÷ {len(past)} = {m.average(past):.2f} students.")
        line(box,f"Recent meals carry more weight. Sum of attendance × weight ÷ total weight = {numerator} ÷ {sum(weights)} = {numerator/sum(weights):.2f}.")
        line(box,f"No-shows use total absences ÷ total bookings. {booked-total} ÷ {booked}. Multiply the attendance share by {d['values']['count']} current bookings.")
        line(box,f"Ridge uses {d['train']} training meals, weekday indicators, bookings, previous attendance, recent average and absence rate. Preliminary bookings can change.")
        data_table(self.body,["Date","Booked","Actual","Weight","Product"],
                   [[r.day,str(r.bookings),str(r.actual),str(w),str(r.actual*w)] for r,w in zip(past,weights)],
                   [148,108,108,108,108],(1,2,3,4))

    def performance(self):
        self.section("Model Performance")
        scores=self.data["scores"]
        line(self.body,"Walk-forward test at historical booking deadlines. Error = predicted − actual. Lower MAE means fewer students missed on average.")
        if len(scores)<5:
            line(self.body,p.ML_MESSAGE,NAVY,True)
        if not scores:
            return line(self.body,"At least five comparable test meals are required.")
        data_table(self.body,["Method","Meals","MAE","RMSE","Bias","Under %"],
            [[k,*[fmt(v[x]) for x in ("n","mae","rmse","bias","under")]] for k,v in scores.items()],
            [164,75,78,80,80,90],(1,2,3,4,5))
        best=min(v["mae"] for v in scores.values())
        line(self.body,"Lowest observed MAE   ·   "+", ".join(k for k,v in scores.items() if v["mae"]==best),GREEN,True)
        line(self.body,"Historical comparison only. Results are uncertain and do not change the booking default.")
        if self.app.demo:
            line(self.body,"Synthetic demonstration. These scores cannot establish real-world accuracy.",RED,True)

    def history(self,page=0):
        if self.app.busy:
            return
        def ready(rows):
            self.data["history"]=rows
            self.records(page)
        self.request(p.history,ready,True)

    def records(self,page):
        row=self.section("Prediction History")
        rows=self.data["history"]
        if page:
            action(row,"Previous",lambda:self.records(page-1))
        if len(rows)>6*(page+1):
            action(row,"Next",lambda:self.records(page+1))
        line(self.body,f"{len(rows)} saved predictions. Latest per meal, method and phase counts toward recorded error.")
        for (kind,method,phase),score in p.performance(rows).items():
            line(self.body,f"{kind} • {method} • {phase}    MAE {score['mae']:.2f} over {score['n']} meals",GREEN)
        for d in rows[6*page:6*page+6]:
            box=card(self.body)
            line(box,f"{d['day']}   {d['kind']}   /   {d['method']}   ·   {d['phase']}   ·   {d['stamp'][:19]}",NAVY,True)
            err=d["error"]
            detail="Cancelled" if d["is_cancelled"] else "Awaiting finalized attendance" if err is None else (
                f"Actual {d['actual']}   ·   Error {err:+d}   ·   Absolute {abs(err)}   ·   "+("Under" if err<0 else "Over" if err else "Exact"))
            line(box,f"Booked {d['bookings']}   ·   Predicted {d['predicted']}   ·   {d['kg']:.3f} kg   ·   {detail}")

