"""Filtered administrator satisfaction summaries."""
import config
from modules import feedback as f,menu
from ui.insight_charts import Insights,REVIEWS,fmt
from ui.report_center import line
from ui.student_management import action,bar
from ui.food_menu import pick,entry
from ui.preparation import card
from ui.theme import GREEN,NAVY,RED,SLATE,SUCCESS


def filters(page,admin=False):
    values=list(page.filters)
    row=bar(page.body)
    fields=[]
    for i,label in enumerate(("From","To")):
        field=entry(row,"" if values[i]==f.ALL[i] else values[i],145)
        field.configure(placeholder_text=label+" YYYY-MM-DD")
        field.pack(side="left",padx=4)
        fields.append(field)
    def apply():
        for i,w in enumerate(fields):
            values[i]=w.get().strip() or f.ALL[i]
        if admin:
            values[5]=food.get().strip()
        page.filters=tuple(values)
        page.listing()
    def reset():
        page.filters=f.ALL
        page.listing()
    action(row,"Apply filters",apply,"primary",135)
    action(row,"Reset",reset,width=90)
    row=bar(page.body)
    pick(row,values[2],("All Meals",*menu.KINDS),lambda v:values.__setitem__(2,v),135)
    pick(row,values[3],("All ratings","1","2","3","4","5"),lambda v:values.__setitem__(3,v),118)
    if admin:
        pick(row,values[4],("All categories",*f.CATEGORIES),lambda v:values.__setitem__(4,v),183)
        food=entry(row,values[5],138)
        food.configure(placeholder_text="Food item")
        food.pack(side="left")


from ui.request_management import RequestManagement


class Reviews(RequestManagement,Insights):
    permission=f.ADMIN
    plots=REVIEWS
    filters=f.ALL

    def listing(self):
        if self.app.busy or self.app.dialog:
            return
        self.clear("directory")
        self.notice=line(self.body,"Checking eligible attendance and feedback…",NAVY,True)
        filters(self,True)
        def ready(data):
            self.data=data
            self.overview()
        self.request(lambda auth:f.dashboard(auth,self.filters),ready,True)

    def overview(self):
        self.clear("directory")
        d=self.data
        self.notice=line(self.body,"Student satisfaction   /   Finalized visits   ·   Account-linked feedback",NAVY,True)
        row=bar(self.body)
        action(row,"Request Feedback",self.request_form,"primary",182)
        action(row,"Manage requests",self.requests,width=175)
        filters(self,True)
        self.cards([("Responses",str(d["n"]),"Matching replies"),
            ("Overall rating",fmt(d["average"]," / 5"),"Mean stars"),
            ("Positive",fmt(d["positive"],"%"),"4 or 5 stars"),
            ("Low ratings",fmt(d["low"],"%"),"1 or 2 stars"),
            ("Participation",fmt(d["participation"],"%"),f"{d['eligible']} eligible visits"),
            ("Highest rated",d["top"] or "N/A",f"{config.FEEDBACK_MINIMUM}+ replies per group")])
        row=bar(self.body)
        action(row,"Charts",lambda:self.show_graph(REVIEWS[0]),"primary",120)
        action(row,"Recommendations",self.tips,width=180)
        action(row,"Smart Prediction",lambda:self.app.navigate("Smart Prediction"),width=180)
        box=card(self.body)
        line(box,"Satisfaction by meal   /   Mean stars and responses",NAVY,True,16)
        line(box,"    ·    ".join(f"{k}  {v:.2f} ({n})" for k,(n,v) in d["meals"].items()) or "No matching responses.")
        line(box,"Reported categories",NAVY,True)
        line(box,"    ·    ".join(f"{k} ({n})" for k,n in d["categories"].most_common()) or "No responses.")
        line(self.body,"Recent responses   ·   Account details hidden. Free text can identify the author.",NAVY,True)
        for r in d["recent"]:
            box=card(self.body)
            line(box,f"{r['meal_date']}   {r['meal_type']}   ·   {r['rating']} / 5   ·   {r['category'] or 'Unclassified'}",
                 RED if r["rating"]<=2 else SUCCESS if r["rating"]>=4 else SLATE,True)
            if r["comments"]:
                line(box,r["comments"])

    def tips(self):
        self.clear("directory")
        self.notice=line(self.body,"Recommendations   /   Evidence for review",NAVY,True,18)
        action(bar(self.body),"Overview",self.overview)
        line(self.body,"Rating and category filters narrow replies. Operations cover the selected dates, meals and foods. Associations cannot establish a cause.")
        for tip in self.data["tips"] or ["No rule triggered with the available evidence."]:
            line(card(self.body),tip,NAVY,True,16)
        line(self.body,"Review with the kitchen team. No menu or quantity has been changed.",GREEN,True)

