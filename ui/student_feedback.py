"""Personal review inbox. Student identity is taken only from the session."""
from datetime import timedelta
import tkinter as tk
import customtkinter as c
import config
from modules import feedback as f,feedback_requests as requests
from ui.request_management import deadline
from ui.feedback_dashboard import filters
from ui.student_management import ManagedPage,bar,action
from ui.report_center import line
from ui.dashboard import text
from ui.preparation import card
from ui.food_menu import pick
from ui.theme import NAVY,INK,WHITE,SLATE,RED,GREEN,AMBER,LINE,SUCCESS


class StudentFeedback(ManagedPage):
    permission=f.SELF

    def __init__(self,app):
        super().__init__(app)
        self.history=getattr(app,"personal_history",False)
        app.personal_history=False
        self.filters=f.ALL
        self.countdowns=[]
        self.current=None

    def notify_changes(self,previous,current):
        if self.app.busy or self.app.dialog:
            return
        if self.view=="directory":
            if self.history:
                shown={d["request_id"] for d in self.data[1] if d["editable"]}
                if shown-set(dict(current[1])):
                    self.listing()
                    return
            elif previous!=current:
                self.listing()
                return
        elif self.view=="form" and self.current:
            d=self.current
            close=dict(current[int(bool(d["feedback_id"]))]).get(d["request_id"])
            if not close:
                self.message("This request or edit window has closed. Your draft cannot be submitted.",RED)
                self.send.configure(state="disabled")
                return
            d["closes_at"]=close
        now=self.app.auth.clock()
        for label,d in self.countdowns:
            if label.winfo_exists():
                label.configure(text="Deadline   "+requests.local(d["closes_at"])+"     ·     "+
                                requests.remaining(d,now)+" remaining")
                if f.utc(d["closes_at"])-now<=timedelta(hours=1):
                    label.configure(fg_color=AMBER,text_color=INK,corner_radius=5)
                else:
                    label.configure(fg_color="transparent",text_color=GREEN)

    def listing(self,note=""):
        if self.app.busy or self.app.dialog:
            return
        self.clear("directory")
        self.notice=line(self.body,"Loading your meals…",NAVY,True)
        filters(self)
        def ready(data):
            self.data=data
            self.show(0,note)
        self.request(lambda auth:f.personal(auth,self.filters),ready,True)

    def switch(self,value):
        self.history=value
        self.filters=f.ALL
        self.listing()

    def show(self,page,note=""):
        self.clear("directory")
        self.notice=line(self.body,note or "My feedback   /   Completed meals with confirmed attendance",SUCCESS if note else NAVY,True)
        row=bar(self.body)
        for i,label in enumerate(("Feedback requests","Feedback history")):
            action(row,label,lambda i=i:self.switch(bool(i)),"primary" if self.history==i else "secondary",185)
        if self.history:
            filters(self)
        self.countdowns=[]
        rows=self.data[int(self.history)]
        if not self.history:
            if not rows:
                line(card(self.body),"No feedback requests are currently available.",SLATE,True,16)
                return
            line(self.body,"Your feedback has been requested by the hostel administration.",GREEN,True,16)
            line(self.body,"Participation is voluntary. You can skip any request.")
        row=bar(self.body)
        if page:
            action(row,"Previous",lambda:self.show(page-1))
        if len(rows)>6*(page+1):
            action(row,"Next",lambda:self.show(page+1))
        line(row,f"{len(rows)} {'meal' if len(rows)==1 else 'meals'}   ·   Page {page+1}")
        for d in rows[page*6:page*6+6]:
            box=card(self.body)
            line(box,f"{d['meal_date']}    {d['meal_type']}   /   "+" • ".join(d["food_items"]),NAVY,True)
            if not self.history:
                line(box,d["title"],NAVY,True,17)
                if d["instructions"]:
                    line(box,d["instructions"])
                self.countdowns.append((deadline(box,d,self.app.auth.clock()),d))
            if self.history:
                line(box,f"{d['rating']} / 5   ·   {d['category'] or 'Unclassified'}   ·   {d['created_at']}   ·   "+("Editable" if d["editable"] else "Closed"))
                if d["comments"]:
                    line(box,d["comments"])
            row=bar(box)
            if self.history:
                action(row,"View details",lambda d=d:self.details(d))
            if not self.history or d["editable"]:
                action(row,"Edit feedback" if self.history else "Submit Feedback",lambda d=d:self.form(d),"primary",150)

    def details(self,d):
        self.clear("directory")
        self.notice=line(self.body,d["meal_date"]+"   /   "+d["meal_type"],NAVY,True,18)
        line(self.body," • ".join(d["food_items"]))
        for key,label in zip(f.FIELDS,f.LABELS):
            line(self.body,f"{label}    {d[key] or 'N/A'} / 5")
        line(self.body,d["category"] or "Unclassified",NAVY,True)
        line(self.body,d["comments"] or "No comments")
        line(self.body,f"Submitted {d['created_at']}   ·   Last update {d['updated_at'] or 'N/A'}")
        action(bar(self.body),"Back",self.listing)

    def form(self,d,reset=False):
        if self.app.busy:
            return
        self.clear("form")
        self.current=d
        self.countdowns=[]
        self.notice=line(self.body,f"{d['meal_date']}    {d['meal_type']}   /   "+" • ".join(d["food_items"]),NAVY,True,17)
        if not d["feedback_id"]:
            line(self.body,d["title"]+"   ·   "+d["instructions"],NAVY,True)
            self.countdowns.append((deadline(self.body,d,self.app.auth.clock()),d))
        line(self.body,f"Voluntary and linked to your account. Edit within {config.FEEDBACK_HOURS} hours while the request is open.")
        box=card(self.body)
        self.ratings=[None if reset else d[k] for k in f.FIELDS]
        self.stars=[]
        for i,label in enumerate(f.LABELS):
            row=bar(box)
            text(row,label,14,NAVY,True,width=160).pack(side="left",padx=6)
            buttons=[]
            for n in range(1,6):
                button=tk.Button(row,text=f"★ {n}",font=("Segoe UI",11),width=6,relief="flat",takefocus=True,
                                 fg=INK,activebackground=AMBER,activeforeground=INK,highlightcolor=NAVY,
                                 highlightthickness=2,highlightbackground=LINE,command=lambda i=i,n=n:self.rate(i,n))
                button.pack(side="left",padx=3)
                button.bind("<Return>",lambda e,b=button:b.invoke())
                buttons.append(button)
            self.stars.append(buttons)
            self.rate(i,self.ratings[i])
        row=bar(self.body)
        self.category="Choose category" if reset else d["category"] or "Choose category"
        pick(row,self.category,f.CATEGORIES,lambda v:setattr(self,"category",v),215)
        line(row,f"Optional comments   ·   Up to {config.FEEDBACK_LIMIT} characters")
        self.comments=c.CTkTextbox(self.body,height=82,wrap="word",fg_color=WHITE,text_color=INK,
                                   font=(self.root.typeface,15),border_width=1,border_color=SLATE)
        self.comments.pack(fill="x",padx=8)
        if not reset:
            self.comments.insert("1.0",d["comments"] or "")
        row=bar(self.body)
        self.send=action(row,"Submit Feedback",lambda:self.submit(d),"primary",174)
        action(row,"Clear Form",lambda:self.form(d,True))
        action(row,"Cancel",self.listing)

    def rate(self,i,value):
        self.ratings[i]=value
        for n,b in enumerate(self.stars[i],1):
            b.configure(bg=AMBER if value and n<=value else WHITE,relief="sunken" if value==n else "flat")

    def submit(self,d):
        if None in self.ratings or self.category not in f.CATEGORIES:
            return self.message("Select all five ratings and a category.",RED)
        args=(d["menu_id"],tuple(self.ratings),self.category,self.comments.get("1.0","end-1c"),
              bool(d["feedback_id"]),d["updated_at"] or d["created_at"],d["request_id"])
        def saved(_):
            self.app.layout.notification_task=None
            self.app.layout.notification_due=0
            self.app.layout.set_pending(max(0,self.app.layout.feedback_count-int(not d["feedback_id"])))
            self.history=True
            self.filters=f.ALL
            self.listing("Feedback saved successfully.")
        self.confirm("Submit feedback?",f"{d['meal_date']}   {d['meal_type']}   ·   Overall {self.ratings[0]} / 5   ·   {self.category}",
                     "Confirm submission",lambda:self.request(lambda auth:f.save(auth,*args),saved,True))

