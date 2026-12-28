"""Administrator pages inside the shared dashboard shell."""
from copy import copy
from dataclasses import replace
import logging
import sqlite3
import tkinter as tk

import config
from modules import students as service, menu
from modules.password_manager import Denied
from ui import components as ui
from ui.dashboard import grid, heading, menu_button, metric, panel, separator, text
from ui.theme import BG, WHITE, LINE, NAVY, INK, GREEN, SUCCESS, SLATE, RED

DEPARTMENTS = ("Artificial Intelligence and Data Science", "Artificial Intelligence and Machine Learning",
               "Computer Science and Engineering", "Information Technology",
               "Electronics and Communication Engineering", "Electrical and Electronics Engineering",
               "Mechanical Engineering", "Civil Engineering", "Other")
YEARS = ("First Year", "Second Year", "Third Year", "Fourth Year", "Fifth Year")
LABELS = ("Registration number", "Full name", "Room number", "Department", "Academic year", "Username")


def shorten(value, limit):
    value = str(value)
    return value if len(value) <= limit else value[:limit-1] + "…"


def bar(parent):
    line = ui.frame(parent, BG, 0)
    line.pack(fill="x", padx=6, pady=6)
    return line


def action(parent, label, fn, kind="secondary", width=130):
    button = ui.button(parent, label, fn, kind, width, 36)
    button.pack(side="left", padx=(0, 8))
    return button


class ManagedPage:
    permission = service.PAGE
    def __init__(self, app):
        self.app = app
        self.body = app.layout.body
        self.root = app.root
        self.pending = self.debounce = self.original = self.selected = None
        self.view = None
        self.batch = None

    def stop_rows(self):
        if self.batch:
            self.root.after_cancel(self.batch)
            self.batch = None

    def stop(self):
        self.stop_rows()
        self.stop_request()

    def stop_request(self):
        for job in (self.pending, self.debounce):
            if job:
                self.root.after_cancel(job)
        self.pending = self.debounce = None

    def clear(self, view):
        self.stop()
        self.original = None
        self.view = view
        for widget in self.body.winfo_children():
            widget.destroy()
        self.app.layout.canvas.yview_moveto(0)

    def guard(self, proceed):
        if self.app.busy or self.app.dialog:
            return True
        if self.original is None or self.values() == self.original:
            return False

        def discard():
            # Logout has its own cancel button. Leave a valid, clean form behind it.
            self.same.set(False)
            self.sync()
            for key, value in self.original.items():
                entry = self.fields[key]
                entry.delete(0, "end")
                entry.insert(0, value)
            proceed()

        self.confirm("Discard unsaved changes?", "Your changes will be lost.", "Discard", discard, True)
        return True

    def confirm(self, title, message, label, accept, danger=False, back='Cancel'):
        app = self.app
        if app.busy or app.dialog:
            return
        app.warning = False
        app.dialog = ui.frame(app.page, NAVY, 0)
        app.dialog.place(relwidth=1, relheight=1)
        card = panel(app.dialog)
        card.place(relx=.5, rely=.5, anchor="center")
        text(card, title, 22, NAVY, True).pack(anchor="w", padx=28, pady=(24, 12))
        if len(message)>420 or message.count("\n")>12:
            import customtkinter as c
            area = c.CTkScrollableFrame(card,width=465,height=280,fg_color=WHITE,scrollbar_button_color=SLATE,
                                        scrollbar_button_hover_color=NAVY)
            area.pack(padx=20)
            text(area,message,15,INK,wraplength=430,width=440).pack()
        else:
            text(card, message, 15, INK, wraplength=440, width=448).pack(padx=28)
        buttons = ui.frame(card)
        buttons.pack(fill="x", padx=28, pady=24)

        def approved():
            app.dismiss()
            accept()

        cancel = action(buttons, back, app.dismiss)
        action(buttons, label, approved, "danger" if danger else "primary", 180)
        app.dialog.grab_set()
        tk.Frame.focus_set(cancel)

    def request(self, job, done, write=False):
        if self.app.busy or self.app.dialog:
            return
        self.stop_request()
        self.app.busy = write
        auth = copy(self.app.auth)
        future = self.app.worker.submit(job, auth)

        def finish():
            self.pending = None
            if not future.done() or self.app.dialog:
                self.pending = self.root.after(35, finish)
                return
            self.app.busy = False
            try:
                self.app.auth.authorize(self.permission)
                result = future.result()
            except menu.Invalid as error:
                self.invalid(error)
            except service.Invalid as error:
                for key, message in error.errors.items():
                    self.errors[key].configure(text=message)
                self.fields[next(iter(error.errors))].focus_set()
                self.message("Review the highlighted fields.", RED)
            except Denied as error:
                if not self.app.auth.session:
                    self.app.login("Session ended. Sign in again.")
                else:
                    self.message(str(error), RED)
            except (sqlite3.Error, OSError, ValueError, OverflowError) as error:
                logging.warning("Directory operation failed: %s", type(error).__name__)
                self.message("Unable to finish. Check storage and retry.", RED)
            else:
                done(result)

        self.pending = self.root.after(30, finish)

    def message(self, message, color=SUCCESS):
        self.notice.configure(text=message, text_color=color)

class Management(ManagedPage):
    def __init__(self, app):
        super().__init__(app)
        self.query = service.Query()

    def listing(self, notice=""):
        if self.app.busy or self.app.dialog:
            return
        self.clear("directory")
        self.notice = text(self.body, "Loading students…")
        self.notice.pack(pady=24)
        query = self.query
        self.request(lambda auth: service.directory(auth, query),
                     lambda data: self.build_list(data, notice))

    def build_list(self, data, notice):
        self.clear("directory")
        cards = grid(self.body, 4)
        for i, (title, key, note, symbol) in enumerate([
                ("Registered students", "total", "All accounts", "Student Management"),
                ("Active students", "active", "Access enabled", "Check"),
                ("Inactive students", "inactive", "Access disabled", "Student profile"),
                ("Added this month", "added", "New registrations", "Calendar")]):
            metric(cards, i, 4, title, str(data[key]), note, symbol, SUCCESS if i == 1 else SLATE)
        tools = bar(self.body)
        action(tools, "+  Add Student", self.form, "primary", 148)
        text(tools, "Search", 14, NAVY, True).pack(side="left", padx=(8, 10))
        self.search = ui.field(tools)
        self.search.configure(height=36, placeholder_text="Search name, ID, room, department or username",
                              placeholder_text_color=SLATE)
        if self.query.search:
            self.search.insert(0, self.query.search)
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search.bind("<KeyRelease>", self.search_changed)
        self.search.bind("<<Paste>>", self.search_changed)
        self.search.bind("<<Cut>>", self.search_changed)
        action(tools, "Reset filters", self.reset, "link", 112)
        choices = bar(self.body)

        def pick(key, caption, options, width):
            commands = [(str(label), lambda v=value: self.filter(**{key: v})) for label, value in options]
            button = menu_button(choices, shorten(caption, 17), commands, width)
            button.configure(font=ui.font(choices, 13, True))
            button.pack(side="left", padx=(0, 6))

        q = self.query
        pick("department", q.department or "All departments",
             [("All departments", "")] + [(v, v) for v in data["departments"]], 168)
        pick("year", f"Year {q.year}" if q.year else "All years",
             [("All years", 0)] + [(f"Year {v}", v) for v in data["years"]], 108)
        pick("status", q.status, [(v, v) for v in ("All accounts", "Active", "Inactive")], 135)
        pick("sort", "Sort by " + q.sort, [(v, v) for v in service.SORT], 172)
        action(choices, "↓ Descending" if q.descending else "↑ Ascending",
               lambda: self.filter(descending=not q.descending), "link", 118)
        self.notice = text(self.body, notice or "Select a row and press Enter for details or Space for actions.",
                           13, SUCCESS if notice else SLATE, bool(notice))
        self.notice.pack(fill="x", padx=8)
        self.results = ui.frame(self.body, BG, 0)
        self.results.pack(fill="x")
        self.draw_results(data)

    def search_changed(self, event):
        if self.debounce:
            self.root.after_cancel(self.debounce)

        def apply():
            self.debounce = None
            if self.query.search != self.search.get():
                self.filter(search=self.search.get())

        self.debounce = self.root.after(250, apply)

    def reset(self):
        self.query = service.Query()
        self.listing()

    def filter(self, **changes):
        if "page" not in changes:
            changes["page"] = 1
        changes.setdefault("search", self.search.get())
        self.query = replace(self.query, **changes)
        if set(changes) <= {"search", "page", "size"}:
            query = self.query
            self.message("Searching…", SLATE)
            self.request(lambda auth: service.directory(auth, query), self.draw_results)
        else:
            self.listing()

    def draw_results(self, data):
        self.stop_rows()
        for widget in self.results.winfo_children():
            widget.destroy()
        if self.notice.cget("text") == "Searching…":
            self.message("Select a row and press Enter for details or Space for actions.", SLATE)
        self.query = replace(self.query, page=data["page"])
        self.records = data["rows"]
        self.selected = None
        row = bar(self.results)
        text(row, f'{data["count"]:,} matching records', 15, NAVY, True).pack(side="left", padx=(0, 20))
        choices = [(f"{n} per page", lambda size=n: self.filter(size=size)) for n in service.SIZES]
        menu_button(row, f"{self.query.size} per page", choices, 134).pack(side="left")
        for label, step in (("Next", 1), ("Previous", -1)):
            target = data["page"] + step
            btn = ui.button(row, label, lambda p=target: self.filter(page=p), "secondary", 90, 34)
            if not 1 <= target <= data["pages"]:
                btn.configure(state="disabled", text_color_disabled=SLATE, border_color=LINE)
            btn.pack(side="right")
            if step == 1:
                text(row, f'Page {data["page"]} of {data["pages"]}', 13).pack(side="right", padx=10)
        card = panel(self.results)
        card.pack(fill="x", padx=6, pady=4)
        if not self.records:
            message = "No matches. Try another search or reset filters." if data["total"] else "No students registered yet. Choose Add Student to begin."
            text(card, message, 16, SLATE).pack(pady=40)
            return
        self.rows = []
        self.table_row(card, ["S.No.", "Registration", "Student name", "Room", "Department",
                              "Year", "Status", "Actions"])
        self.draw_batch(card, data["offset"])

    def draw_batch(self, card, offset):
        # Yield to the event loop between batches on large pages.
        self.batch = None
        start = len(self.rows)
        for index in range(start, min(start + 10, len(self.records))):
            r = self.records[index]
            self.table_row(card, [offset+index+1, r["registration_number"], r["full_name"],
                                  r["room_number"], r["department"], r["academic_year"],
                                  "Active" if r["is_active"] else "Inactive", "Actions  ▾"], index)

        if len(self.rows) < len(self.records):
            self.batch = self.root.after(10, self.draw_batch, card, offset)

    def table_row(self, card, values, index=None):
        header = index is None
        bg = BG if header else WHITE
        line = tk.Frame(card, bg=bg, highlightthickness=0, takefocus=not header)
        line.pack(fill="x", padx=8, pady=(6 if header else 0, 0))
        tk.Frame(card, bg=LINE, height=1).pack(fill="x", padx=8)
        weights = [6, 15, 20, 9, 18, 7, 12, 13]
        for column, value in enumerate(values):
            line.columnconfigure(column, weight=weights[column], uniform="row")
            badge = not header and column == 6
            link = not header and column == 7
            color = SUCCESS if value == "Active" else SLATE
            label = tk.Label(line, text=str(value), width=1, anchor="w" if column in (1,2,4) else "center",
                             bg=color if badge else bg, fg=WHITE if badge else GREEN if link else NAVY if header else INK,
                             font=(self.root.typeface, 10, "bold" if header or link or column==2 else "normal"),
                             cursor="hand2" if link else "", padx=0, pady=2, bd=0)
            label.grid(row=0, column=column, sticky="ew", padx=4, pady=7)
            if not header:
                label.bind("<Button-1>", lambda e, i=index: self.select(i))
                if link:
                    label.bind("<ButtonRelease-1>", lambda e, i=index: self.options(i))
                else:
                    label.bind("<Double-Button-1>", lambda e, i=index: self.view_student(i))
                if column in (1,2,3,4):
                    label.bind("<Configure>", lambda e, v=str(value): self.fit(e, v))
        if not header:
            self.rows.append(line)
            line.bind("<FocusIn>", lambda e: self.highlight(index))
            line.bind("<Return>", lambda e: self.view_student(index))
            line.bind("<space>", lambda e: self.options(index))
            line.bind("<Down>", lambda e: self.select(min(index+1, len(self.rows)-1)))
            line.bind("<Up>", lambda e: self.select(max(index-1, 0)))

    def fit(self, event, value):
        label = event.widget
        width = event.width - 2
        def measure(s):
            return int(label.tk.call("font", "measure", label.cget("font"), s))
        if measure(value) > width:
            low, high = 0, len(value)
            while low < high:
                mid = (low+high+1)//2
                if measure(value[:mid]+"…") <= width:
                    low = mid
                else:
                    high = mid-1
            value = value[:low]+"…"
        if label.cget("text") != value:
            label.configure(text=value)

    def select(self, index):
        self.rows[index].focus_set()
        self.highlight(index)

    def highlight(self, index):
        for i, bg in ((self.selected, WHITE), (index, LINE)):
            if i is not None:
                line = self.rows[i]
                line.configure(bg=bg)
                for col, cell in enumerate(line.winfo_children()):
                    if col != 6:
                        cell.configure(bg=bg)
        self.selected = index

    def options(self, index):
        r = self.records[index]
        line = self.rows[index]
        if hasattr(line, "actions"):
            line.actions.destroy()
        menu = line.actions = tk.Menu(line, tearoff=False, bg=WHITE, fg=INK, activebackground=GREEN,
                       activeforeground=WHITE, font=(self.root.typeface, 11))
        menu.add_command(label="View", command=lambda: self.view_student(index))
        menu.add_command(label="Edit", command=lambda: self.form(r))
        if r["is_active"]:
            menu.add_command(label="Reset Password", command=lambda: self.reset_password(r))
        menu.add_command(label="Deactivate" if r["is_active"] else "Reactivate",
                         command=lambda: self.toggle(r))
        menu.tk_popup(line.winfo_rootx()+line.winfo_width()-150, line.winfo_rooty()+line.winfo_height())


    def view_student(self, index):
        sid = self.records[index]["student_id"]
        self.request(lambda auth: service.details(auth, sid), self.details)

    def details(self, record):
        self.clear("details")
        heading(self.body, "Student details", "Read-only profile")
        info = panel(self.body)
        info.pack(fill="x", padx=6)
        for i, (key, caption) in enumerate(zip(service.FIELDS, LABELS)):
            info.columnconfigure(i%2, weight=1, uniform="details")
            item = ui.frame(info)
            item.grid(row=i//2, column=i%2, padx=16, pady=8, sticky="nsew")
            text(item, caption, 13).pack(anchor="w")
            text(item, str(record[key]), 16, NAVY, True, wraplength=320).pack(anchor="w")
        for i, (key, caption) in enumerate((("created_at", "Registered (UTC)"), ("last_login", "Last login (UTC)"))):
            item = ui.frame(info)
            item.grid(row=3, column=i, padx=16, pady=8, sticky="ew")
            text(item, caption, 13).pack(anchor="w")
            text(item, (record[key] or "Never")[:19].replace("T", " "), 15, NAVY, True).pack(anchor="w")
        heading(self.body, "Meal history", "All finalized attendance" if record["total"] else "No meal records yet")
        cards = grid(self.body, 4)
        rate = record["percent"]
        for i, (title, value, icon) in enumerate([
                ("Confirmed", record["confirmed"], "Check"), ("Attended", record["attended"], "Meal Attendance"),
                ("Cancelled", record["cancelled"], "Calendar"),
                ("Attendance", "—" if rate is None else f"{rate:.1f}%", "Analytics")]):
            metric(cards, i, 4, title, str(value), "Eligible bookings" if i==3 else "Meals", icon, SLATE)
        active = record["is_active"]
        self.notice = text(self.body, "●  Active account" if active else "●  Inactive account", 14,
                           SUCCESS if active else SLATE, True)
        self.notice.pack(anchor="w", padx=10, pady=6)
        buttons = bar(self.body)
        action(buttons, "Edit student", lambda: self.form(record), "primary")
        if active:
            action(buttons, "Reset password", lambda: self.reset_password(record), width=156)
        action(buttons, "Deactivate" if active else "Reactivate", lambda: self.toggle(record),
               "danger" if active else "primary")
        action(buttons, "Back to students", self.listing, width=158)

    def reset_password(self, record):
        def show(identity):
            uid, name, number = identity
            if uid != record["user_id"]:
                self.message("The account changed. Refresh before resetting.", RED)
                return
            self.app.reset_student(uid, name, number)
        self.request(lambda auth: auth.locate(record["registration_number"]), show)

    def toggle(self, record):
        active = not bool(record["is_active"])
        label = "Reactivate" if active else "Deactivate"
        message = ("Login access will be restored. Cancelled bookings will stay cancelled." if active
                   else "Login and current sessions will be disabled. Future pending bookings and "
                        "today’s open, unprepared bookings will be cancelled. Past records are preserved.")
        identity = record["full_name"] + "  ·  " + record["registration_number"]

        def update():
            self.request(lambda auth: service.set_active(auth, record["student_id"], active),
                         lambda _: self.listing("✓  Account " + label.lower() + "d."), write=True)

        self.confirm(label + " student?", identity+"\n\n"+message, label, update, not active)

    def values(self):
        return {key: field.get() for key, field in self.fields.items()}

    def cancel(self):
        if not self.guard(self.listing):
            self.listing()

    def form(self, record=None):
        if self.app.busy or self.app.dialog:
            return
        self.clear("edit" if record else "add")
        self.record = record
        heading(self.body, "Edit student" if record else "Add student", "All fields are required")
        card = panel(self.body)
        card.pack(fill="x", padx=6)
        self.fields, self.errors = {}, {}
        for i, (key, title) in enumerate(zip(service.FIELDS, LABELS)):
            card.columnconfigure(i%2, weight=1, uniform="form")
            cell = ui.frame(card)
            cell.grid(row=i//2, column=i%2, sticky="nsew", padx=16, pady=(14, 0))
            text(cell, title, 14, NAVY, True).pack(anchor="w", pady=(0, 6))
            line = ui.frame(cell)
            line.pack(fill="x")
            entry = self.fields[key] = ui.field(line)
            entry.pack(side="left", fill="x", expand=True)
            if record:
                entry.insert(0, str(record[key]))
            if key in ("department", "academic_year"):
                if key == "department":
                    items = [(name, "" if name=="Other" else name) for name in DEPARTMENTS]
                    hint = "Choose or type a department"
                else:
                    items = [(year, str(j+1)) for j, year in enumerate(YEARS)] + [("Other", "")]
                    hint = "Choose or type a year number"
                entry.configure(placeholder_text=hint, placeholder_text_color=SLATE)
                choices = [(name, lambda v=value, e=entry: self.fill(e, v)) for name, value in items]
                menu_button(line, "List", choices, 72).pack(side="right", padx=(6, 0))
            error = self.errors[key] = text(cell, "", 13, RED)
            error.pack(anchor="w", pady=(2, 0))
        self.same = tk.BooleanVar(master=self.root)
        checkbox = tk.Checkbutton(card, text="Use registration number as username", variable=self.same,
                                  bg=WHITE, fg=NAVY, activebackground=WHITE, activeforeground=GREEN,
                                  highlightbackground=WHITE, highlightcolor=GREEN, selectcolor=WHITE,
                                  font=(self.root.typeface, 10), command=self.sync)
        checkbox.grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=10)
        self.fields["registration_number"].bind("<KeyRelease>", lambda e: self.sync())
        self.original = self.values()
        hint = ("Changing login identifiers requires confirmation." if record else
                f"A temporary password will appear once. It expires in {config.TEMPORARY_MINUTES} minutes.")
        self.notice = text(self.body, hint, 14, SLATE, True)
        self.notice.pack(anchor="w", padx=10, pady=12)
        buttons = bar(self.body)
        self.submit = action(buttons, "Save Changes" if record else "Create Student", self.save, "primary", 162)
        if not record:
            action(buttons, "Clear Form", lambda: self.guard(self.form) or self.form())
        action(buttons, "Cancel", self.cancel)
        self.fields["registration_number"].focus_set()

    def fill(self, entry, value):
        entry.delete(0, "end")
        entry.insert(0, value)
        entry.focus_set()

    def sync(self):
        field = self.fields["username"]
        field.configure(state="normal")
        if self.same.get():
            field.delete(0, "end")
            field.insert(0, self.fields["registration_number"].get())
            field.configure(state="disabled")
            field._entry.configure(disabledforeground=SLATE, disabledbackground=WHITE)

    def save(self):
        if self.app.busy or self.app.dialog:
            return
        self.sync()
        values = self.values()
        for error in self.errors.values():
            error.configure(text="")
        if self.record:
            def update():
                sid = self.record["student_id"]
                self.request(lambda auth: service.edit(auth, sid, values, confirmed=True),
                             lambda _: self.listing("✓  Student details saved."), write=True)

            if any(self.original[k] != values[k].strip() for k in ("registration_number", "username")):
                self.confirm("Change login identifiers?",
                             f"Registration: {values['registration_number']}\nUsername: {values['username']}\n\n"
                             "The student will need these details to sign in.", "Save changes", update)
            else:
                update()
        else:
            self.message("Creating student…", SLATE)
            self.request(lambda auth: service.register(auth, values), self.created, write=True)

    def created(self, result):
        _, secret = result
        self.original = None
        self.query = service.Query()
        self.app.once("Temporary password",
                      f"Student created. Give this password privately to the student. It expires in "
                      f"{config.TEMPORARY_MINUTES} minutes. A password change is required at sign-in.",
                      secret, lambda: self.app.navigate(service.PAGE))

