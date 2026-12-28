import tkinter as tk

from modules.password_manager import strength
from ui import components as ui
from ui.theme import NAVY, WHITE, SLATE, AMBER, INK, GREEN, RED, SUCCESS


class Form:
    """Shared account form with native paste, tab order and keyboard submission."""
    def __init__(self, root, title, hint):
        brand = ui.frame(root, NAVY, 0)
        brand.place(x=0, y=0, relwidth=.40, relheight=1)
        intro = ui.frame(brand, NAVY)
        intro.place(relx=.10, rely=.5, anchor="w")
        ui.logo(intro).pack(anchor="w", pady=24)
        ui.label(intro, "Hostel Mess Management\nand Food Wastage Tracker",
                 26, WHITE, True).pack(anchor="w")
        rule = ui.frame(intro, AMBER, 0)
        rule.configure(height=3, width=48)
        rule.pack(anchor="w", pady=24)
        ui.label(intro, "Plan Meals. Reduce Waste.", 18, WHITE).pack(anchor="w")
        panel = ui.frame(root, border=1)
        panel.place(relx=.70, rely=.5, anchor="center")
        self.body = ui.frame(panel)
        self.body.pack(padx=32, pady=16)
        ui.label(self.body, title, 26, NAVY, True).pack(anchor="w")
        ui.label(self.body, hint, 14, SLATE, wraplength=404, width=408).pack(
            anchor="w", pady=(4, 8))
        self.inputs = {}
        self.hidden = []
        self.visible = tk.BooleanVar(master=root)
        self.level = None

    def field(self, name, secret=False, measure=False):
        ui.label(self.body, name, 14, NAVY, True).pack(anchor="w", pady=(4, 0))
        entry = ui.field(self.body, secret)
        entry.configure(height=38)
        entry.pack(fill="x", pady=(2, 4))
        self.inputs[name] = entry
        if secret:
            self.hidden.append(entry)
        if measure:
            self.variable = tk.StringVar(master=self.body)
            entry.configure(textvariable=self.variable)
            self.variable.trace_add("write", self.update_strength)
        return entry

    def update_strength(self, *args):
        if self.level is None:
            return
        rating = strength(self.variable.get())
        fill = {"Weak": RED, "Moderate": AMBER, "Strong": SUCCESS}[rating]
        self.level.configure(text="  " + rating + "  ", fg_color=fill,
                             text_color=INK if rating == "Moderate" else WHITE)

    def reveal(self):
        for field in self.hidden:
            field.configure(show="" if self.visible.get() else "•")

    def clear(self):
        self.visible.set(False)
        self.reveal()
        for entry in self.hidden:
            entry.delete(0, "end")

    def finish(self, caption, action, back=None, back_label="Cancel"):
        if self.hidden:
            row = ui.frame(self.body)
            row.pack(fill="x", pady=4)
            self.toggle = tk.Checkbutton(row, text="Show password", variable=self.visible,
                                         command=self.reveal, bg=WHITE, fg=NAVY, selectcolor=WHITE,
                                         activebackground=WHITE, activeforeground=GREEN,
                                         highlightbackground=WHITE, highlightcolor=GREEN,
                                         highlightthickness=2, font=(self.body.winfo_toplevel().typeface, 10))
            self.toggle.pack(side="left")
            if hasattr(self, "variable"):
                self.level = ui.label(row, "", 13, WHITE, True, corner_radius=8)
                self.level.pack(side="right")
                self.update_strength()
        self.notice = ui.label(self.body, "", 14, NAVY, wraplength=404, width=408)
        self.notice.configure(height=42)
        self.notice.pack()
        self.primary = ui.button(self.body, caption, action, width=408)
        self.primary.pack(fill="x", pady=4)
        if back:
            self.back = ui.button(self.body, back_label, back, "link", height=36)
            self.back.pack()
        for entry in self.inputs.values():
            entry.bind("<Return>", lambda event: action())
        if self.inputs:
            first = next(iter(self.inputs.values()))
            self.body.after(100, first.focus_set)
