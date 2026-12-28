"""Shared dashboard layout and widgets. All colours come from theme."""
import tkinter as tk
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import customtkinter as c
from PIL import Image, ImageDraw, ImageFont

from ui import components as ui
from ui.theme import BG, WHITE, GREEN, NAVY, AMBER, SLATE, INK, RED, SUCCESS, LINE

ADMIN = ["Student Management", "Food Menu", "Meal Attendance", "Food Estimation",
         "Smart Prediction", "Wastage Tracker", "Analytics", "Reports", "Feedback", "Settings"]
STUDENT = ["Student profile", "Today's menu", "Meal schedule", "Attendance history",
           "Food feedback", "Change password"]
TITLES = {"Student profile": "My Profile", "Today's menu": "Today's Menu",
          "Meal schedule": "Meal Booking", "Attendance history": "Attendance History",
          "Food feedback": "Feedback", "Change password": "Change Password"}
ICONS = {"Smart Prediction":"E9D9", "Dashboard": "E80F", "Student Management": "E716", "Food Menu": "E8A5",
         "Meal Attendance": "E73A", "Food Estimation": "E8EF", "Wastage Tracker": "E74D",
         "Analytics": "E9D2", "Reports": "E8A5", "Feedback": "E8BD", "Settings": "E713",
         "Logout": "E8AC", "Student profile": "E77B", "Today's menu": "E8A5",
         "Meal schedule": "E787", "Attendance history": "E81C", "Food feedback": "E8BD",
         "Change password": "E72E", "Expand": "E76C", "Collapse": "E700", "Refresh": "E72C",
         "Cash": "E8C7", "Check": "E73E", "Clock": "E823", "Calendar": "E787"}


@lru_cache(maxsize=64)
def _drawing(name, color, size):
    if name == "Brand":
        image = Image.new("RGBA", (96, 96))
        draw = ImageDraw.Draw(image)
        draw.pieslice((4, 12, 92, 92), 0, 180, fill=WHITE)
        draw.ellipse((46, 4, 82, 40), fill=AMBER)
        draw.polygon([(10, 9), (38, 14), (44, 42), (16, 36)], fill=WHITE)
        draw.line((21, 22, 43, 44), fill=NAVY, width=3)
        return image
    path = Path("C:/Windows/Fonts/segmdl2.ttf")
    if not path.exists():
        return None
    font = ImageFont.truetype(str(path), size*3)
    image = Image.new("RGBA", (size*4, size*4))
    ImageDraw.Draw(image).text((size*2, size*2), chr(int(ICONS[name], 16)),
                               font=font, fill=color, anchor="mm")
    return image


def icon(name, color, size=17):
    # Share only pixels. Tk image callbacks must not retain old page widgets.
    image = _drawing(name, color, size)
    side = 26 if name == "Brand" else size+4
    return c.CTkImage(image, size=(side, side)) if image else None


def text(parent, value, size=14, color=SLATE, bold=False, **kwargs):
    return ui.label(parent, value, size, color, bold, **kwargs)


def chip(parent, status):
    colors = {"Cancelled": RED, "High": RED, "Moderate": AMBER, "Low": SUCCESS, "Confirmed": SUCCESS,
              "Demo Data": AMBER, "Pending": AMBER, "Incomplete": AMBER,
              "Present": SUCCESS, "Absent": RED, "Not Booked": AMBER}
    fill = colors.get(status, LINE)
    return text(parent, f"  {status}  ", 12, INK if fill in (AMBER, LINE) else WHITE,
                True, fg_color=fill, corner_radius=7)


def panel(parent):
    return ui.frame(parent, WHITE, 12, 1)


def grid(parent, columns):
    box = ui.frame(parent, BG, 0)
    box.pack(fill="x")
    for col in range(columns):
        box.columnconfigure(col, weight=1, uniform="same")
    return box


def metric(box, index, cols, title, value, note, symbol, color=GREEN):
    card = panel(box)
    card.grid(row=index//cols, column=index%cols, sticky="nsew", padx=6, pady=6)
    line = ui.frame(card)
    line.pack(fill="x", padx=16, pady=(12, 0))
    text(line, title, 14 if cols == 3 else 13, SLATE, True).pack(side="left")
    text(line, "", image=icon(symbol, color, 18), width=22).pack(side="right")
    text(card, value, 16 if value=="Not Available" else 25 if len(value) < 14 else 18, NAVY, True, wraplength=200).pack(anchor="w", padx=16)
    text(card, note, 13, color, True).pack(anchor="w", padx=16, pady=(0, 12))


def heading(body, title, note=""):
    row = ui.frame(body, BG, 0)
    row.pack(fill="x", padx=8, pady=(14, 8))
    text(row, title, 19, NAVY, True).pack(side="left")
    text(row, note, 13).pack(side="right")


def separator(parent):
    rule = tk.Frame(parent, bg=LINE, height=1, bd=0)
    rule.pack(fill="x", padx=14)


def table(parent, headings, rows, weights, badge=False):
    card = panel(parent)
    card.pack(fill="x", padx=6)
    for index, values in enumerate([headings, *rows]):
        if index:
            separator(card)
        line = ui.frame(card, WHITE, 0)
        line.pack(fill="x", padx=12, pady=9)
        for col, value in enumerate(values):
            line.columnconfigure(col, weight=weights[col], uniform="cells")
            if index and badge and col == len(values)-1:
                cell = chip(line, value)
            else:
                cell = text(line, value, 13 if not index else 14,
                            SLATE if not index else INK, not index or col == 0)
                if index and col == 1:
                    cell.configure(wraplength=132)
            cell.grid(row=0, column=col, sticky="e" if 2 <= col <= 6 else "w", padx=(8, 2) if col == 7 else 3)


def menu_button(parent, label, choices, width, symbol=None):
    menu = tk.Menu(parent, tearoff=False, bg=WHITE, fg=INK, activebackground=GREEN,
                   activeforeground=WHITE, relief="flat", font=(parent.winfo_toplevel().typeface, 11))
    for name, action in choices:
        menu.add_command(label=name, command=action)

    def open_menu():
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty()+button.winfo_height())

    button = ui.button(parent, label + "  ▾", open_menu, "secondary", width, 36)
    if symbol:
        button.configure(image=icon(symbol, NAVY))
    return button


class Layout:
    def __init__(self, app, title, name):
        self.app = app
        self.parent = app.page
        self.name = name
        self.admin = app.auth.session.role == "admin"
        self.sidebar()
        self.feedback_count=0
        self.notification_due=0
        self.notification_task=None
        self.invitations=None
        if not self.admin:
            button=self.controls["Food feedback"]
            self.feedback_badge=tk.Label(self.side,bg=AMBER,fg=INK,font=(app.root.typeface,10,"bold"),
                                         padx=5,cursor="hand2")
            self.feedback_badge.bind("<Button-1>",lambda e:button.invoke())
        main = ui.frame(self.parent, BG, 0)
        main.pack(side="left", fill="both", expand=True)
        header = ui.frame(main, WHITE, 0)
        header.pack(fill="x")
        title_box = ui.frame(header)
        title_box.pack(side="left", padx=(20, 8), pady=12)
        text(title_box, title, 20 if len(title)>18 else 24, NAVY, True).pack(anchor="w")
        text(title_box, "Welcome, " + (name.split() or ["User"])[0][:18], 13).pack(anchor="w")
        items = [("Settings" if self.admin else "My Profile", lambda: app.navigate("Settings")),
                 ("Change password", lambda: app.navigate("Change password")),
                 ("Logout", lambda: app.navigate("Logout"))]
        menu_button(header, "Profile", items, 104, "Student profile").pack(side="right", padx=(8, 20))
        refresh = ui.button(header, "Refresh", app.refresh, "primary", 108, 36)
        refresh.configure(image=icon("Refresh", WHITE))
        refresh.pack(side="right")
        self.clock = text(header, "", 13, SLATE, True)
        self.clock.pack(side="right", padx=16)
        self.time()
        if app.demo:
            chip(header, "Demo Data").pack(side="right")
        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0, borderwidth=0)
        bar = c.CTkScrollbar(main, command=self.canvas.yview, fg_color=BG, button_color=LINE,
                             button_hover_color=SLATE, width=12, orientation="vertical")
        bar.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(fill="both", expand=True)
        content = ui.frame(self.canvas, BG, 0)
        item = self.canvas.create_window(0, 0, window=content, anchor="nw")
        # Height-only resize events do not require laying out every card.
        def resize(event):
            if event.width != getattr(self, "_body_width", None):
                self._body_width = event.width
                self.canvas.itemconfigure(item, width=event.width)
        self.canvas.bind("<Configure>", resize)
        content.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.body = ui.frame(content, BG, 0)
        self.body.pack(fill="x", padx=(14, 4), pady=(12, 20))

    def set_pending(self,count):
        self.feedback_count=count
        if count:
            self.feedback_badge.configure(text=str(count))
            self.feedback_badge.place(in_=self.controls["Food feedback"],relx=1,x=-3,y=1,anchor="ne")
            self.feedback_badge.lift()
        else:
            self.feedback_badge.place_forget()
        if hasattr(self,"dashboard_badge"):
            self.dashboard_badge.configure(text=f"  {count} pending  " if count else "  No pending requests  ",
                fg_color=AMBER if count else LINE)
            self.inbox_button.configure(text="Submit Feedback" if count else "Feedback requests",
                                        state="normal" if count else "disabled")

    def time(self):
        self.clock.configure(text=self.app.auth.clock().astimezone().strftime("%a, %d %b %Y   ·   %I:%M %p"))

    def sidebar(self):
        app = self.app
        side = ui.frame(self.parent, NAVY, 0)
        self.side = side
        side.pack_propagate(False)
        side.pack(side="left", fill="y")
        top = ui.frame(side, NAVY, 0)
        top.pack(fill="x", padx=10, pady=12)
        self.brand = text(top, "  Hostel Mess", 18, WHITE, True,
                          image=icon("Brand", WHITE), compound="left")
        self.toggle_images = [icon(name, WHITE, 19) for name in ("Collapse", "Expand")]
        toggle = ui.button(top, "", app.collapse, "nav", 46, 46)
        toggle.configure(image=self.toggle_images[0], anchor="center")
        toggle.pack(side="left")
        # CTk's release animation clears its hover flag for 100 ms. A fresh
        # press inside the same button must remain eligible during that time.
        toggle.bind("<ButtonPress-1>", toggle._on_enter)
        self.controls = {"Collapse": toggle}
        self.tip = tk.Label(self.parent, bg=INK, fg=WHITE, padx=10, pady=5,
                            font=(app.root.typeface, 10, "bold"), borderwidth=0)
        for action in ["Dashboard", *(ADMIN if self.admin else STUDENT), "Logout"]:
            selected = (action == app.screen or action == "Dashboard" and app.screen.endswith("dashboard")
                        or not self.admin and app.screen == "Settings" and action == "Student profile")
            button = ui.button(side, TITLES.get(action, action), lambda a=action: app.navigate(a),
                               "active" if selected else "nav", 196, 36 if self.admin else 38)
            button.configure(image=icon(action, WHITE))
            button.pack(side="bottom" if action == "Logout" else "top", fill="x", padx=10, pady=2)
            self.controls[action] = button
        for key,button in self.controls.items():
            def show(event, key=key):
                self.show_tip(key)
            button.bind("<Enter>", show)
            button.bind("<Leave>", self.hide_tip)
            tk.Frame.bind(button, "<FocusIn>", show, add="+")
            tk.Frame.bind(button, "<FocusOut>", self.hide_tip, add="+")
            tk.Frame.bind(button, "<Escape>", self.hide_tip, add="+")
        self.role = text(side, "Administrator" if self.admin else "Student", 12, LINE)
        name = self.name if len(self.name) <= 20 else self.name[:17]+"…"
        self.account = text(side, name, 15, WHITE, True)
        self.set_collapsed(app.collapsed)

    def hide_tip(self, event=None):
        self.tip.place_forget()

    def show_tip(self, key):
        if not self.app.collapsed and key != "Collapse":
            return
        label = TITLES.get(key, key)
        if key == "Collapse":
            label = "Expand sidebar" if self.app.collapsed else "Collapse sidebar"
        button = self.controls[key]
        self.tip.configure(text=label)
        self.tip.place(in_=button, relx=1, rely=.5, x=12, anchor="w")
        self.tip.lift()

    def set_collapsed(self, small):
        self.hide_tip()
        self.side.configure(width=66 if small else 216)
        if small:
            self.brand.pack_forget()
            self.role.pack_forget()
            self.account.pack_forget()
        else:
            self.brand.pack(side="left", padx=4)
            self.role.pack(side="bottom", anchor="w", padx=20, pady=(0, 6))
            self.account.pack(side="bottom", anchor="w", padx=20, pady=(8, 0))
        for key,button in self.controls.items():
            if key == "Collapse":
                button.configure(image=self.toggle_images[small])
            else:
                button.configure(text="" if small else TITLES.get(key, key),
                                 anchor="center" if small else "w")
