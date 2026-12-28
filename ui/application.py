"""Screen lifecycle. The worker handles bcrypt. Only the Tk thread touches widgets."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import logging
from copy import copy
from modules import dashboard_service as service
from ui import dashboard, settings
from ui.student_management import Management
from ui.food_menu import Planner
from ui.meal_records import Records
from ui.preparation import Preparation
from ui.wastage import Tracker
import tkinter as tk

import config
from modules.password_manager import Denied
from ui import admin_dashboard, student_dashboard, components as ui
from ui.login import Form
from ui.theme import AMBER, BG, INK, NAVY, SLATE, WHITE

POLICY = "Use at least 12 characters and at most 72 UTF-8 bytes."
ID = "Username or student registration number"


class Application:
    def __init__(self, root, auth, demo=False):
        self.management = None
        self.demo = demo
        self.layout = self.poll = None
        self.collapsed = False
        self.filters = service.DEFAULT
        self.root, self.auth = root, auth
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.page = self.dialog = self.form = None
        root.protocol("WM_DELETE_WINDOW", self.close)
        for key in ("<KeyPress>", "<ButtonPress>", "<MouseWheel>"):
            root.bind_all(key, self.activity, add="+")
        root.bind("<MouseWheel>", self.scroll, add="+")
        root.bind("<Prior>", lambda e: self.scroll(e, -1), add="+")
        root.bind("<Next>", lambda e: self.scroll(e, 1), add="+")
        root.bind("<FocusIn>", self.reveal_focus, add="+")
        root.bind("<F5>", lambda e: self.refresh())
        if demo and auth.authenticated:
            self.home()
        elif auth.needs_setup():
            self.setup()
        else:
            self.login()
        root.after(1000, self.tick)

    def close(self):
        if self.busy:
            return
        if self.management and self.management.guard(self.close):
            return
        if self.management:
            self.management.stop()
        self.auth.logout()
        self.worker.shutdown(wait=False)
        self.root.destroy()

    def show(self, name):
        if self.management:
            self.management.stop()
            self.management = None
        if self.poll:
            self.root.after_cancel(self.poll)
            self.poll = None
        self.layout = None
        if self.page:
            self.page.destroy()
        self.dialog = self.form = None
        self.screen = name
        self.page = ui.frame(self.root, BG, 0)
        self.page.pack(fill="both", expand=True)
        return self.page

    def fields(self, title, hint):
        self.form = Form(self.show(title), title, hint)
        return self.form

    def run(self, operation, success):
        if self.busy or self.dialog:
            return
        self.busy = True
        form = self.form
        form.primary.configure(text_color_disabled=WHITE, state="disabled")
        ui.notify(form.notice, "Please wait…")
        future = self.worker.submit(operation)

        def finish():
            if not future.done():
                self.root.after(50, finish)
                return
            self.busy = False
            form.primary.configure(state="normal")
            form.clear()
            try:
                result = future.result()
            except Denied as error:
                if self.screen in ("Change password", "Reset student password") and not self.auth.session:
                    self.login(str(error))
                else:
                    ui.notify(form.notice, str(error), True)
            except (sqlite3.Error, OSError, ValueError):
                ui.notify(form.notice, "Unable to verify the request. Check local storage.", True)
            else:
                success(result)

        self.root.after(50, finish)

    def submit(self, method, success):
        if self.busy or self.dialog:
            return
        values = tuple(field.get() for field in self.form.inputs.values())
        self.run(lambda: method(*values), success)

    def setup(self):
        f = self.fields("Create administrator", POLICY)
        f.field("Administrator username")
        f.field("Full name")
        f.field("Password", True, True)
        f.field("Confirm password", True)
        f.finish("Create administrator", lambda: self.submit(self.auth.setup, self.code))

    def code(self, value):
        self.once("Recovery code", "Write this code down and store it securely offline. "
                  "It appears only once. You need it to recover your administrator account.",
                  value, lambda: self.login("Sign in with your new password."))

    def once(self, title, message, value, done):
        f = self.fields(title, message)
        ui.label(f.body, value, 16, NAVY, True, wraplength=400).pack(pady=24)
        f.finish("I have stored it securely", done)
        if title == "Temporary password":
            ui.notify(f.notice, "Shown once. Do not save this password.")
            f.notice.configure(fg_color=AMBER, text_color=INK, corner_radius=8)
            f.primary.configure(text="I have handed it to the student")

    def login(self, message=""):
        if self.busy:
            return
        self.auth.logout()
        self.report_filters = None
        self.filters = service.DEFAULT
        self.collapsed = False
        f = self.fields("Log in", "For students and mess administrators")
        f.field(ID)
        f.field("Password", True)
        f.finish("Login", lambda: self.submit(self.auth.login, self.navigate),
                 self.recovery, "Forgot password?")
        if message:
            ui.notify(f.notice, message)

    def recovery(self):
        if self.busy:
            return
        f = self.fields("Forgot password?", "Students: contact the hostel administrator in person "
                        "for a temporary password. Administrators: use your offline recovery code.")
        f.finish("Recover administrator account", self.recover_admin, self.login, "Back to login")

    def recover_admin(self):
        f = self.fields("Administrator recovery", POLICY)
        f.field("Administrator username")
        f.field("Recovery code", True)
        f.field("New password", True, True)
        f.field("Confirm new password", True)
        f.finish("Reset password", lambda: self.submit(self.auth.recover, self.code), self.login)

    def change(self):
        forced = self.auth.session.must_change
        f = self.fields("Change password", ("Temporary password in use. " if forced else "") + POLICY)
        f.field("Current password", True)
        f.field("New password", True, True)
        f.field("Confirm new password", True)
        f.finish("Save changes", lambda: self.submit(self.auth.change,
                 lambda _: self.login("Password changed. Sign in again.")),
                 self.login if forced else self.home)

    def locate(self):
        f = self.fields("Reset student password", "Verify the student's identity in person first.")
        f.field(ID)

        def found(profile):
            uid, name, number = profile
            self.reset_student(uid, name, number)

        f.finish("Find student", lambda: self.submit(self.auth.locate, found), self.home)

    def reset_student(self, uid, name, number):
        directory = self.management is not None
        back = (lambda: self.navigate("Student Management")) if directory else self.home
        f = self.fields("Reset student password", "Confirm the student and enter your own password.")
        ui.label(f.body, name + " · " + number, 16, NAVY, True,
                 wraplength=400).pack(pady=8)
        f.field("Administrator password", True)

        def reset(password):
            return self.auth.reset_student(number, uid, password)

        def deliver(value):
            self.once("Temporary password", f"Give this to the student privately. It expires in "
                      f"{config.TEMPORARY_MINUTES} minutes and must be changed at sign-in.",
                      value, back)

        f.finish("Issue temporary password", lambda: self.submit(reset, deliver), back)

    def home(self):
        self.navigate("Dashboard")

    def navigate(self, action):
        if self.busy or self.dialog:
            return
        if self.management and self.management.guard(lambda: self.navigate(action)):
            return
        try:
            meal = action == "Add Meal"
            if meal:
                action = "Food Menu"
            add = action == "Add Student"
            if add:
                action = "Student Management"
            if action == "Dashboard" and self.auth.session:
                action = self.auth.session.role.title() + " dashboard"
            self.auth.authorize(action)
            if action in ("Smart Prediction","Feedback","Food feedback"):
                from ui.prediction_dashboard import Prediction
                from ui.feedback_dashboard import Reviews
                from ui.student_feedback import StudentFeedback
                self.show(action)
                self.layout=dashboard.Layout(self,action,service.profile(self.auth)["name"])
                page={"Smart Prediction":Prediction,"Feedback":Reviews,"Food feedback":StudentFeedback}[action]
                self.management=page(self)
                self.management.listing()
            elif action=="Reports":
                from ui.report_center import Reports
                self.show(action)
                self.layout = dashboard.Layout(self,action,service.profile(self.auth)["name"])
                self.management = Reports(self)
                self.management.listing()
            elif action=="Analytics":
                from ui.analytics_dashboard import Analytics
                self.show(action)
                self.layout = dashboard.Layout(self,action,service.profile(self.auth)["name"])
                self.management = Analytics(self)
                self.management.listing()
            elif action in ("Food Estimation","Wastage Tracker"):
                self.show(action)
                self.layout = dashboard.Layout(self,action,service.profile(self.auth)["name"])
                self.management = Tracker(self) if action=="Wastage Tracker" else Preparation(self)
                self.management.listing()
            elif action in ("Meal Attendance","Attendance history","Meal schedule"):
                self.show(action)
                self.layout = dashboard.Layout(self,dashboard.TITLES.get(action,action),service.profile(self.auth)["name"])
                self.management = Records(self,action)
                self.management.listing()
            elif action in ("Food Menu", "Today's menu"):
                self.show(action)
                self.layout = dashboard.Layout(self, dashboard.TITLES.get(action, action), service.profile(self.auth)["name"])
                self.management = Planner(self, action)
                if meal:
                    self.management.form()
                else:
                    self.management.listing()
            elif action == "Student Management":
                self.show(action)
                self.layout = dashboard.Layout(self, action, service.profile(self.auth)["name"])
                self.management = Management(self)
                if add:
                    self.management.form()
                else:
                    self.management.listing()
            elif action == "Change password":
                self.change()
            elif action == "Reset student password":
                self.locate()
            elif action == "Logout":
                self.prompt(False)
            else:
                self.load(action)
        except Denied:
            self.login("Access denied. Sign in again.")
        except sqlite3.Error as error:
            self.failure(action, error)

    def reveal_focus(self, event):
        if not self.layout or self.dialog:
            return
        canvas = self.layout.canvas
        widget = event.widget
        if not str(widget).startswith(str(self.layout.body)):
            return
        y = widget.winfo_rooty() - canvas.winfo_rooty()
        if y < 0 or y + widget.winfo_height() > canvas.winfo_height():
            canvas.yview_moveto(max(0, canvas.canvasy(y)-12) / max(1, canvas.bbox("all")[3]))

    def scroll(self, event, pages=None):
        if self.layout and not self.dialog:
            canvas = self.layout.canvas
            if canvas.bbox("all")[3] > canvas.winfo_height():
                canvas.yview_scroll(pages or -int(event.delta/120), "pages" if pages else "units")

    def refresh(self):
        if self.management and self.management.view == "directory":
            self.management.listing()
        elif self.layout and not self.poll:
            self.navigate(self.screen)

    def collapse(self):
        # Changing the viewport never navigates, submits or discards a draft.
        if self.layout and not self.dialog:
            self.collapsed = not self.collapsed
            self.layout.set_collapsed(self.collapsed)

    def failure(self, action, error):
        # Avoid displaying paths or private fields from database exceptions.
        logging.warning("Page load failed (%s)", type(error).__name__)
        page = self.show("Unable to load records")
        ui.label(page, "Records unavailable. Check database access and try again.", 16, NAVY).pack(pady=32)
        ui.button(page, "Retry", lambda: self.navigate(action)).pack(pady=8)
        ui.button(page, "Log out", self.login).pack(pady=8)

    def load(self, action):
        page = self.show(action)
        loading = ui.label(page, "Loading records…", 15, SLATE)
        loading.pack(pady=32)
        title = dashboard.TITLES.get(action, action)
        auth = copy(self.auth)
        if action == "Admin dashboard":
            future = self.worker.submit(service.admin, auth, self.filters)
            render = admin_dashboard.render
        elif action == "Student dashboard":
            future = self.worker.submit(service.student, auth)
            render = student_dashboard.render
        elif action in ("Settings", "Student profile"):
            future = self.worker.submit(service.profile, auth)
            render = settings.render
        else:
            loading.destroy()
            self.layout = dashboard.Layout(self, title, auth.session.username)
            body = self.layout.body
            dashboard.heading(body, title)
            box = dashboard.panel(body)
            box.pack(fill="x", padx=6)
            note = "This feature is not yet available."
            ui.label(box, note, 16, NAVY).pack(pady=24)
            ui.button(box, "Back to dashboard", self.home, width=180).pack(pady=(0, 24))
            return

        def finish():
            self.poll = None
            if not future.done() or self.dialog:
                self.poll = self.root.after(30, finish)
                return
            try:
                data = future.result()
                self.auth.authorize(action)
            except Denied:
                self.login("Session ended. Sign in again.")
                return
            except (sqlite3.Error, OSError, ValueError) as error:
                self.failure(action, error)
                return
            loading.destroy()
            self.layout = dashboard.Layout(self, title, data["name"])
            render(self, self.layout.body, data)

        self.poll = self.root.after(20, finish)

    def activity(self, event):
        if not self.busy and not self.dialog:
            self.auth.touch()

    def dismiss(self):
        self.dialog.destroy()
        self.dialog = None
        self.auth.touch()
        self.page.focus_set()

    def prompt(self, warning):
        if self.dialog:
            self.dialog.destroy()
        self.warning = warning
        self.dialog = ui.frame(self.page, NAVY, 0)
        self.dialog.place(relwidth=1, relheight=1)
        box = ui.frame(self.dialog)
        box.place(relx=.5, rely=.5, anchor="center")
        title = "Session ending soon" if warning else "Log out?"
        ui.label(box, title, 24, NAVY, True).pack(padx=32, pady=(32, 8))
        self.timer = ui.label(box, "You will need to sign in again.", 15, SLATE)
        self.timer.pack(padx=32, pady=8)
        row = ui.frame(box)
        row.pack(padx=32, pady=24)
        stay = ui.button(row, "Stay signed in" if warning else "Cancel", self.dismiss, width=144)
        stay.pack(side="left", padx=8)
        ui.button(row, "Log out", self.login, "danger").pack(side="right", padx=8)
        self.dialog.grab_set()
        tk.Frame.focus_set(stay)

    def poll_requests(self):
        from time import monotonic
        from modules.feedback_requests import student_state
        view=self.layout
        if view.admin or self.dialog:
            return
        if view.notification_task is None:
            if monotonic()>=view.notification_due:
                view.notification_task=self.worker.submit(student_state,copy(self.auth))
            return
        if not view.notification_task.done():
            return
        task=view.notification_task
        view.notification_task=None
        view.notification_due=monotonic()+9
        try:
            current=task.result()
        except (Denied,sqlite3.Error,OSError,ValueError):
            return
        previous=view.invitations
        view.invitations=current
        view.set_pending(len(current[0]))
        if self.screen=="Food feedback" and self.management:
            self.management.notify_changes(previous,current)

    def tick(self):
        self.root.after(1000, self.tick)
        if self.busy or not self.auth.session:
            return
        try:
            self.auth.authorize("Logout")
        except (Denied, sqlite3.Error):
            self.login("Session ended. Please sign in again.")
            return
        if self.layout:
            self.layout.time()
            self.poll_requests()
        seconds = int(self.auth.remaining())
        if seconds <= 60:
            if not self.dialog or not self.warning:
                self.prompt(True)
            self.timer.configure(text=f"Automatic logout in {seconds} seconds.",
                                 fg_color=AMBER, text_color=INK)

