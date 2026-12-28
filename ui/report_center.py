"""Administrator reports. Tk owns all widgets, the application worker owns I/O."""
from copy import copy
from datetime import datetime
from threading import Event
import json
import os
from pathlib import Path
from tkinter import filedialog
import customtkinter as c
from PIL import Image

from modules import analytics as a, maintenance as store, menu, reports as r, report_files as files
from modules.password_manager import Denied
from ui import components as ui
from ui.dashboard import grid, text
from ui.food_menu import pick, entry
from ui.preparation import card
from ui.student_management import ManagedPage, action, bar
from ui.theme import NAVY, GREEN, SUCCESS, RED, SLATE, AMBER, WHITE

TABS=("Generate Reports","Report Preview","Export History","Database Backup","Database Recovery")


def line(parent,value,color=SLATE,bold=False,size=14):
    label=text(parent,value,size,color,bold,wraplength=605)
    label.pack(anchor="w",padx=15,pady=5)
    return label


def build(auth,title,filters,charts,demo,cancel,extended):
    snapshot=r.preview(auth,title,filters,charts,demo,cancel.is_set,extended)
    images=[]
    for name,buf in files.graphs(snapshot):
        if cancel.is_set():
            raise Denied("Preview cancelled.")
        images.append((name,Image.open(buf).copy()))
    return snapshot,images


class Reports(ManagedPage):
    permission="Reports"

    def __init__(self,app):
        super().__init__(app)
        self.filters=getattr(app,"report_filters",None) or a.DEFAULT
        self.title=r.TYPES[1]
        self.format="PDF"
        self.extended=False
        self.include=True
        self.folder=self.snapshot=self.output=None
        self.tab=0

    def run(self,label,job,done,recovery=False,cancel=None):
        app=self.app
        if app.busy or app.dialog:
            return
        app.busy=True
        app.layout.canvas.yview_moveto(0)
        self.message(label+"…   Please wait.",NAVY)
        progress=c.CTkProgressBar(self.body,mode="indeterminate",progress_color=GREEN,fg_color=WHITE)
        progress.pack(after=self.notice,fill="x",padx=15)
        progress.start()
        if cancel:
            stop=ui.button(self.body,"Cancel preview",cancel.set,"secondary",160,32)
            stop.pack(after=progress,pady=5)
        future=app.worker.submit(job,copy(app.auth))
        def poll():
            if not future.done():
                self.pending=self.root.after(70,poll)
                return
            self.pending=None
            progress.stop()
            progress.destroy()
            if cancel:
                stop.destroy()
            app.busy=False
            try:
                result=future.result()
                if not recovery:
                    app.auth.authorize(self.permission)
            except Denied as err:
                self.message(str(err),RED)
            except Exception:
                self.message("Operation failed. Check file access, disk space and database availability.",RED)
            else:
                done(result)
        poll()

    def listing(self):
        self.open(self.tab)

    def start(self,index,note=""):
        self.clear("directory")
        self.tab=index
        tabs=grid(self.body,3)
        for i,name in enumerate(TABS):
            ui.button(tabs,name,lambda i=i:self.open(i),"active" if i==index else "secondary",140,34).grid(
                row=i//3,column=i%3,sticky="ew",padx=4,pady=3)
        self.notice=line(self.body,note or "Administrator  /  "+TABS[index],SUCCESS if note else NAVY,True)

    def open(self,index,note=""):
        if self.app.busy or self.app.dialog:
            return
        if index==1 and self.tab==0 and not note:
            return self.preview()
        if index==1 and self.snapshot and not note:
            self.title,self.filters=self.snapshot["title"],self.snapshot["filters"]
            self.extended=self.snapshot["extended"]
            self.include=bool(self.snapshot["charts"])
            if self.tab==1:
                return self.preview()
            note="Previous preview   ·   Refresh to check for changes"
        self.start(index,note)
        if index==0:
            self.form()
        elif index==1:
            if self.snapshot:
                self.display()
            else:
                line(self.body,"Select Generate Reports to prepare a preview.")
        elif index==2:
            self.run("Reading history",r.history,self.history)
        else:
            self.run("Checking backup folder",store.status,lambda d:self.backups(d,note))

    def form(self):
        box=card(self.body)
        line(box,"Report type   /   Export format",NAVY,True,16)
        row=bar(box)
        self.type_button=pick(row,self.title,r.TYPES,self.select_type,290)
        pick(row,self.format,tuple(r.EXT),lambda x:setattr(self,"format",x),105)
        self.check=c.CTkCheckBox(row,text="Include charts",text_color=NAVY,fg_color=GREEN,
                                 hover_color=NAVY,border_color=SLATE,checkmark_color=WHITE)
        self.check.pack(side="left",padx=6)
        if self.include:
            self.check.select()
        self.extra=c.CTkCheckBox(box,text="Include forecast performance, satisfaction and participation",
            text_color=NAVY,fg_color=GREEN,hover_color=NAVY,border_color=SLATE,checkmark_color=WHITE,
            command=lambda:setattr(self,"extended",bool(self.extra.get())))
        self.extra.pack(anchor="w",padx=12,pady=5)
        if self.extended:
            self.extra.select()
        line(box,"Reporting period   /   Meal   /   Aggregation",NAVY,True,16)
        row=bar(box)
        for i,(choices,width) in enumerate(zip((a.PERIODS,a.MEALS,a.INTERVALS),(190,148,130))):
            pick(row,self.filters[i],choices,lambda v,i=i:self.select(i,v),width)
        self.dates=bar(box)
        self.date_fields=[]
        self.draw_dates()
        line(box,"CSV saves separate tables with data notes. Charts and formatting are available in PDF and Excel.")
        row=bar(self.body)
        action(row,"Preview Report",self.preview,width=155)
        action(row,"Generate Report",lambda:self.preview(True),"primary",170)
        action(row,"Reset Filters",self.reset,"link")
        self.location(self.body)

    def select_type(self,title):
        self.title=title
        if title in r.TYPES[:3]:
            self.filters=(("Today","Last 7 days","Last 30 days")[r.TYPES.index(title)],*self.filters[1:])
            self.include=bool(self.check.get())
            self.app.report_filters=self.filters
            self.open(0)

    def reset(self):
        self.filters=self.app.report_filters=a.DEFAULT
        self.extended=False
        self.title,self.include,self.format=r.TYPES[1],True,"PDF"
        self.open(0)

    def select(self,i,v):
        f=list(self.filters)
        f[i]=v
        self.filters=tuple(f)
        if i==0:
            self.draw_dates()
        self.read_dates()

    def draw_dates(self):
        for w in self.dates.winfo_children():
            w.destroy()
        self.date_fields=[]
        custom=self.filters[0]==a.PERIODS[-1]
        today=menu.now(self.app.auth).date()
        values=self.filters[3:] if custom else a.period(today,self.filters[0],"","")
        for name,value,default in zip(("Start date","End date"),values,(today-a.DAY*6,today)):
            text(self.dates,name).pack(side="left",padx=7)
            field=entry(self.dates,str(value or default),140)
            field.pack(side="left",padx=4)
            if custom:
                field.bind("<KeyRelease>",lambda e:self.read_dates())
                self.date_fields.append(field)
            else:
                field.configure(state="readonly")

    def read_dates(self):
        if self.date_fields:
            self.filters=(*self.filters[:3],*(x.get().strip() for x in self.date_fields))
        try:
            a.period(menu.now(self.app.auth).date(),self.filters[0],*self.filters[3:])
        except Denied:
            return
        self.app.report_filters=self.filters

    def location(self,parent):
        row=bar(parent)
        action(row,"Choose folder",self.choose,width=145)
        self.path_label=line(row,str(self.folder or ("Demo workspace / reports" if self.app.demo else store.home(self.app.auth.path)/"reports")))
        self.path_label.configure(wraplength=420)

    def choose(self):
        if self.app.busy:
            return
        folder=filedialog.askdirectory(parent=self.root,mustexist=True)
        if folder:
            self.folder=Path(folder)
            self.path_label.configure(text=folder)

    def preview(self,generate=False):
        if self.app.busy:
            return
        if self.tab==0:
            self.read_dates()
            self.include=bool(self.check.get())
        cancel=Event()
        args=(self.title,self.filters,self.include,self.app.demo,cancel,self.extended)
        def ready(result):
            if cancel.is_set():
                return self.message("Preview cancelled.",SLATE)
            self.snapshot,self.images=result
            self.output=None
            self.start(1)
            self.display()
            if generate:
                self.export(self.format)
        self.run("Preparing report",lambda auth:build(auth,*args),ready,cancel=cancel)

    def display(self):
        s=self.snapshot
        info=dict(r.metadata(s))
        box=card(self.body)
        line(box,s["title"]+("   ·   DEMO DATA" if s["demo"] else ""),NAVY,True,19)
        line(box,s["period"]+"     /     "+info["Filters"])
        t=s["data"]["total"]
        if not t["services"]:
            line(box,"No matching services. Change the period or meal selection.",RED,True)
        else:
            h,rows=s["tables"]["Summary"]
            line(box,"    ·    ".join(f"{h[i]}  {files.show(h[i],rows[0][i])}" for i in (1,3,4,5)),GREEN,True)
            if t["pending"] or t["priced"]<t["measured"]:
                stripe=ui.frame(box,AMBER,0)
                stripe.configure(height=3)
                stripe.pack(fill="x",padx=15)
            line(box,info["Services"]+" services   /   "+info["Coverage"]+"   ·   "+s["stamp"],NAVY)
        row=bar(self.body)
        action(row,"Refresh preview",self.preview,width=155)
        action(row,"Change filters",lambda:self.open(0))
        if self.output:
            self.links(row,self.output)
        row=bar(self.body)
        for fmt in r.EXT:
            action(row,"Export "+fmt,lambda fmt=fmt:self.export(fmt),"primary",140)
        row=bar(self.body)
        text(row,"File name").pack(side="left",padx=5)
        self.stem=entry(row,r.filename(s),460)
        self.stem.pack(side="left")
        self.location(self.body)
        self.table_box=card(self.body)
        self.table(next(iter(s["tables"])))
        for name,image in self.images:
            box=card(self.body)
            line(box,name,NAVY,True,16)
            picture=c.CTkImage(light_image=image,size=(580,int(580*image.height/image.width)))
            c.CTkLabel(box,text="",image=picture).pack(pady=5)

    def table(self,name,page=0):
        box=self.table_box
        for w in box.winfo_children():
            w.destroy()
        tables=self.snapshot["tables"]
        h,rows=tables[name]
        row=bar(box)
        pick(row,name,tuple(tables),self.table,220)
        if page:
            action(row,"Previous",lambda:self.table(name,page-1),width=90)
        if len(rows)>5*(page+1):
            action(row,"Next",lambda:self.table(name,page+1),width=80)
        line(box,f"{len(rows)} {'row' if len(rows)==1 else 'rows'}   /   Page {page+1} of {max(1,(len(rows)+4)//5)}",GREEN,True)
        for values in rows[page*5:page*5+5]:
            line(box,"    ·    ".join(f"{key}  {files.show(key,v)}" for key,v in zip(h,values)),NAVY)

    def export(self,fmt):
        if self.app.busy:
            return
        s,folder,stem=self.snapshot,self.folder,self.stem.get()
        def saved(path):
            self.output=path
            self.start(1,fmt+" export verified   ·   "+path.name)
            self.display()
        def write(overwrite=False):
            self.run("Writing and checking "+fmt,lambda auth:r.export(auth,s,fmt,folder,stem,overwrite),saved)
        try:
            default=store.home(self.app.auth.path)/"reports"
            if folder or default.exists():
                target=r.destination(folder or default,stem,fmt)
                if target.exists():
                    return self.confirm("Replace existing file?",str(target),"Replace",lambda:write(True),True)
            write()
        except (OSError,Denied) as err:
            self.message(str(err),RED)

    def launch(self,path):
        try:
            self.app.auth.authorize(self.permission)
            if path.is_symlink() or not (path.is_dir() or path.is_file() and path.suffix.lower() in (".pdf",".xlsx")):
                raise OSError
            os.startfile(path)
        except (OSError,Denied):
            self.message("Cannot open this location. Refresh and check file availability.",RED)
            self.app.layout.canvas.yview_moveto(0)

    def links(self,row,path):
        action(row,"Open Report",lambda:self.launch(path),width=122)
        action(row,"Open Folder",lambda:self.launch(path.parent),width=120)

    def history(self,rows,page=0):
        self.start(2)
        self.pager(rows,page,self.history)
        for item in rows[page*6:page*6+6]:
            box=card(self.body)
            path=Path(item["name"])
            line(box,item["title"]+"   /   "+item["format"]+"   ·   "+item["status"],NAVY,True,16)
            line(box,item["period"]+"    ·    "+item["generated"])
            line(box,path.name+("   ·   Available" if item["available"] else "   ·   Unavailable"),SUCCESS if item["available"] else RED)
            row=bar(box)
            if item["available"]:
                self.links(row,path)
            action(row,"Regenerate",lambda item=item:self.regenerate(item),width=120)
            action(row,"Remove entry",lambda key=item["id"]:self.confirm("Remove history entry?",
                   "The exported document will remain on disk.","Remove",lambda:self.run("Updating history",
                   lambda auth:r.history(auth,key),self.history),True))

    def regenerate(self,item):
        self.title,self.format,self.include=item["title"],item["format"],bool(item["charts"])
        selection=json.loads(item["filters"])
        self.extended=len(selection)>5
        self.filters=self.app.report_filters=tuple(selection[:5])
        self.preview(True)

    def pager(self,rows,page,callback):
        row=bar(self.body)
        if page:
            action(row,"Previous",lambda:callback(rows,page-1))
        if len(rows)>6*(page+1):
            action(row,"Next",lambda:callback(rows,page+1))
        line(row,f"{len(rows)} entries   /   Page {page+1}")

    def backups(self,d,note="",page=0):
        recovery=self.tab==4
        self.start(self.tab,note or ("Automatic backup failed. Check space and permissions." if d["failure"] else ""))
        if d["failure"] and not note:
            self.notice.configure(text_color=RED)
        box=card(self.body)
        line(box,store.WARNING,NAVY,True)
        rows=d["files"]
        if recovery:
            line(box,"Only restore trusted local files. Close other copies of the application first.",RED,True)
            action(bar(box),"Select backup file",self.browse,"primary",195)
        else:
            line(box,f"Schema {d['version']}    /    {d['size']:,} bytes    /    {len(rows)} backups",NAVY,True,16)
            recent=next((f for f in rows if f["status"]=="Verified"),None)
            line(box,"Last verified copy   ·   "+(datetime.fromtimestamp(recent["stamp"]).strftime("%d %b %Y  %H:%M:%S") if recent else "None"))
            line(box,"Demo workspace / backups" if self.app.demo else str(d["folder"]))
            row=bar(box)
            action(row,"Create Backup",lambda:self.run("Creating verified backup",store.create,
                   lambda info:self.open(3,"Backup created and verified   ·   "+Path(info["path"]).name)),"primary",154)
            action(row,"Open Backup Folder",lambda:self.launch(d["folder"]),width=180)
            action(row,"Refresh Backup List",self.listing,width=176)
            line(box,"Automatic backup   /   Runs while this application is open",NAVY,True)
            row=bar(box)
            self.mode=d["mode"]
            self.mode_button=pick(row,self.mode,store.MODES,lambda v:setattr(self,"mode",v),255)
            action(row,"Save schedule",lambda:self.run("Saving schedule",lambda auth:store.configure(auth,self.mode),
                   lambda _:self.open(3,"Schedule saved   ·   "+self.mode)),width=154)
            line(box,"Daily and weekly schedules catch up on reopening. Pre-migration copies are always required. Keep verified recent and monthly copies.")
        self.pager(rows,page,lambda rows,n:self.backups(d,note,n))
        for item in rows[6*page:6*page+6]:
            box=card(self.body)
            line(box,item["name"],NAVY,True)
            line(box,f"{item['size']:,} bytes   ·   {item['status']}",{"Failed":RED,"Verified":SUCCESS}.get(item["status"],SLATE))
            row=bar(box)
            path=Path(item["path"])
            if recovery:
                action(row,"Compare records",lambda path=path:self.compare(path),width=180)
            else:
                action(row,"Verify Backup",lambda path=path:self.run("Checking backup",
                       lambda auth:store.verify_backup(auth,path),lambda info:self.open(3,"Backup verified   ·   SHA-256 "+info["digest"])),width=155)
                action(row,"Archive copy",lambda path=path:self.confirm("Move backup to archive?",
                       path.name+" will leave this list. You can still select the archived file for recovery.","Archive",
                       lambda:self.run("Archiving",lambda auth:store.archive(auth,path,True),
                       lambda _:self.open(3,"Copy moved to backups / archive")),True),width=145)

    def browse(self):
        if not self.app.busy:
            path=filedialog.askopenfilename(parent=self.root,filetypes=[("SQLite backup","*.db")])
            if path:
                self.compare(path)

    def compare(self,path):
        self.run("Checking schema, integrity and record counts",lambda auth:store.review(auth,path),self.comparison)

    def comparison(self,info):
        self.start(4)
        box=card(self.body)
        line(box,"Review replacement   /   "+Path(info["path"]).name,RED,True,17)
        line(box,info["date"]+"   ·   "+("Fingerprint matched" if info["known"] else "No previous fingerprint. Confirm the source independently."),NAVY)
        line(box,"Current → Backup    /    Row counts",NAVY,True)
        line(box,"     ·     ".join(f"{k}  {n} → {info['counts'][k]}" for k,n in info["current"].items()))
        line(box,"Restoring replaces all records and credentials. A safety backup is created first. Sign in again using the restored credentials.",RED,True)
        line(box,"Current administrator password")
        password=ui.field(box,True)
        password.pack(fill="x",padx=15)
        def confirm():
            value=password.get()
            password.delete(0,"end")
            if not value:
                return self.message("Enter your current administrator password.",RED)
            self.confirm("Restore this database?","Replace the live database with "+Path(info["path"]).name+
                         "? Changes since this backup will be lost. Do not close the application.","Restore database",
                         lambda:self.run("Restoring database",lambda auth:store.restore(auth,info,value,True),
                         lambda _:self.app.login("Database restored. Sign in again."),True),True)
        row=bar(box)
        action(row,"Cancel",self.listing)
        action(row,"Confirm restoration",confirm,"danger",195)

