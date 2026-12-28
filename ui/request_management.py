"""Request controls shared by the administrator feedback views."""
from datetime import datetime, timedelta
from modules import feedback_requests as service, menu
from ui import components as ui
from ui.dashboard import text
from ui.student_management import action,bar
from ui.preparation import card
from ui.food_menu import entry,pick
from ui.report_center import line
from ui.theme import AMBER,INK,NAVY,GREEN,SUCCESS,RED,SLATE,WHITE


def deadline(box,d,now):
    soon=datetime.fromisoformat(d["closes_at"])-now<=timedelta(hours=1)
    label=line(box,"Deadline   "+service.local(d["closes_at"])+"     ·     "+service.remaining(d,now)+" remaining",
               INK if soon else GREEN,True)
    if soon:
        label.configure(fg_color=AMBER,corner_radius=5)
    return label


def field(box,label,value,width=390):
    row=bar(box)
    text(row,label,14,NAVY,True,width=164).pack(side="left",padx=7)
    control=entry(row,value,width)
    control.pack(side="left")
    return control


class RequestManagement:
    def request_form(self):
        if self.app.busy or self.app.dialog:
            return
        self.clear("form")
        self.notice=line(self.body,"Request Feedback   /   Choose a service and response window",NAVY,True,18)
        now=menu.now(self.app.auth)
        box=card(self.body)
        self.day_entry=field(box,"Meal date",str(now.date()-menu.DAY),155)
        self.meal_kind="Dinner"
        pick(self.day_entry.master,self.meal_kind,menu.KINDS,lambda x:setattr(self,"meal_kind",x),160)
        self.title_entry=field(box,"Request title","")
        self.instructions=field(box,"Instructions (optional)","")
        line(box,"Participation is voluntary. Only students marked present on the finalized roll can respond.")
        box=card(self.body)
        line(box,"Local time   ·   YYYY-MM-DD HH:MM",NAVY,True,16)
        self.opening=field(box,"Opening time","")
        self.opening.configure(placeholder_text="Leave blank to open now")
        row=bar(box)
        text(row,"Deadline",14,NAVY,True,width=164).pack(side="left",padx=7)
        self.preset="24 hours"
        def select(value):
            self.preset=value
            self.closing.configure(state="normal" if value==service.PRESETS[-1] else "disabled")
        pick(row,self.preset,service.PRESETS,select,205)
        self.closing=field(box,"Custom closing time","")
        self.closing.configure(placeholder_text="Choose Custom deadline to enter a time",state="disabled")
        line(box,"Preset durations start at opening. A future opening schedules the request automatically.")
        row=bar(self.body)
        action(row,"Create request",self.create_request,"primary",160)
        action(row,"Schedule request",lambda:self.create_request(True),width=170)
        action(row,"Cancel",self.overview,width=98)

    def create_request(self,schedule=False):
        if self.app.busy:
            return
        start=self.opening.get().strip() or None
        if schedule and not start:
            return self.message("Enter a future opening date and time to schedule.",RED)
        args=(self.day_entry.get().strip(),self.meal_kind,self.title_entry.get(),
              self.instructions.get(),start,self.preset,self.closing.get().strip())
        self.request(lambda auth:service.create(auth,*args),
                     lambda _:self.requests("Request scheduled." if start else "Request opened."),True)

    def requests(self,note="",rid=None,page=0):
        if self.app.busy or self.app.dialog:
            return
        self.clear("requests")
        self.notice=line(self.body,"Loading feedback requests…",NAVY,True)
        self.request(lambda auth:service.monitor(auth,rid),
                     lambda rows:self.render_requests(rows,note,rid,page),True)

    def render_requests(self,rows,note,rid,page):
        self.clear("requests")
        self.notice=line(self.body,note or ("Feedback results" if rid else "Feedback requests"),
                         SUCCESS if note else NAVY,True,18)
        row=bar(self.body)
        action(row,"Request Feedback",self.request_form,"primary",175)
        action(row,"All requests" if rid else "Feedback dashboard",
               self.requests if rid else self.listing,width=182)
        action(row,"Refresh",lambda:self.requests(rid=rid,page=page),width=102)
        if not rows:
            line(self.body,"No requests yet. Create one to invite eligible students.")
            return
        if not rid and len(rows)>5:
            row=bar(self.body)
            if page:
                action(row,"Previous",lambda:self.requests(page=page-1))
            if len(rows)>5*(page+1):
                action(row,"Next",lambda:self.requests(page=page+1))
        now=self.app.auth.clock()
        for d in rows[page*5:page*5+5]:
            key=d["request_id"]
            status=d["status"]
            box=card(self.body)
            color={"Active":SUCCESS,"Scheduled":NAVY,"Expired":RED}.get(status,SLATE)
            line(box,f"{status}    /    {d['title']}",color,True,17)
            line(box,f"{d['meal_date']}   ·   {d['meal_type']}    /    "+" • ".join(d["food_items"]),NAVY,True)
            if d["instructions"]:
                line(box,d["instructions"])
            line(box,"Opens   "+service.local(d["opens_at"])+"     ·     Closes   "+service.local(d["closes_at"]))
            if status=="Active":
                deadline(box,d,now)
            percent="N/A" if d["percent"] is None else f"{d['percent']:.1f}%"
            average="N/A" if d["average"] is None else f"{d['average']:.2f} / 5"
            line(box,f"Eligible   {d['eligible']}      Received   {d['received']}      Pending   {d['pending']}      Response   {percent}      Mean   {average}",NAVY,True)
            buttons=bar(box)
            if not rid:
                action(buttons,"View results",lambda k=key:self.requests(rid=k),width=119)
            if status in ("Scheduled","Active"):
                op="Open" if status=="Scheduled" else "Close"
                action(buttons,op+" request",lambda k=key,o=op:self.transition(k,o),
                       "primary" if op=="Open" else "secondary",134)
                action(buttons,"Extend deadline",lambda d=d:self.extend(d),width=146)
                action(buttons,"Cancel request",lambda k=key:self.transition(k,"Cancel"),width=142)
            if rid:
                line(self.body,"Responses   /   Overall, taste, quality, quantity, hygiene",NAVY,True,16)
                if not d["answers"]:
                    line(self.body,"No responses received.")
                for item in d["answers"]:
                    answer=card(self.body)
                    line(answer,"    ·    ".join(str(item[k]) for k in ("rating","taste","quality","quantity","hygiene"))+
                         "     /     "+item["category"],NAVY,True)
                    if item["comments"]:
                        line(answer,item["comments"])

    def transition(self,key,op,end=None):
        def save():
            self.request(lambda auth:service.change(auth,key,op,end),
                         lambda _:self.requests("Request updated."),True)
        if op=="Extend":
            save()
        else:
            message="Eligible students can respond immediately." if op=="Open" else (
                "Submissions and edits will stop immediately. Existing responses will be kept.")
            self.confirm(op+" request?",message,op+" request",save,op!="Open",back="Go back")

    def extend(self,d):
        self.clear("form")
        self.notice=line(self.body,"Extend deadline   /   "+d["title"],NAVY,True,17)
        box=card(self.body)
        line(box,"Current closing time   "+service.local(d["closes_at"]))
        new=datetime.fromisoformat(d["closes_at"])+timedelta(hours=1)
        target=field(box,"New closing time",service.local(new.isoformat()))
        row=bar(box)
        action(row,"Save deadline",lambda:self.transition(d["request_id"],"Extend",target.get()),"primary",160)
        action(row,"Cancel",self.requests)

