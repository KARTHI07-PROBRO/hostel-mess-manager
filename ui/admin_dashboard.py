from modules.estimation import fmt, money
from datetime import date

from modules.dashboard_service import DEFAULT, MEALS, PERIODS, classify, period
from ui import components as ui
from ui.dashboard import grid, heading, menu_button, metric, table, text
from ui.theme import BG, GREEN, NAVY, RED, SLATE

ACTIONS = [("Add Student", "Add Student"), ("Create Menu", "Add Meal"),
           ("Record Attendance", "Meal Attendance"), ("Estimate Food", "Food Estimation"),
           ("Record Wastage", "Wastage Tracker"), ("View Reports", "Reports")]


def kg(grams):
    return "—" if grams is None else f"{grams/1000:,.3f}"


def percentage(value):
    return "—" if value is None else fmt(str(value),"%")


def filters(app, body, data):
    choice, meal, start, end = app.filters
    line = ui.frame(body, BG, 0)
    line.pack(fill="x", padx=6, pady=(0, 6))

    def update(values):
        app.filters = values
        app.refresh()

    def select(value):
        if value != "Custom Date Range":
            update((value, meal, "", ""))
            return
        if custom.winfo_manager():
            custom.pack_forget()
            return
        custom.pack(after=line, fill="x", padx=6, pady=4)
        first.focus_set()

    menu_button(line, choice, [(item, lambda v=item: select(v)) for item in PERIODS],
                196, "Calendar").pack(side="left")
    menu_button(line, meal, [(item, lambda v=item: update((choice, v, start, end)))
                             for item in ("All Meals", *MEALS)], 132).pack(side="left", padx=8)
    ui.button(line, "Reset filters", lambda: update(DEFAULT), "link", 108, 36).pack(side="left")
    first_day, last_day = data["first"], data["last"]
    label = first_day.strftime("%d %b %Y")
    if first_day != last_day:
        label += " – " + last_day.strftime("%d %b %Y")
    text(line, label, 14, NAVY, True).pack(side="right")
    custom = ui.frame(body)

    def entry(title, value):
        text(custom, title).pack(side="left", padx=6)
        field = ui.field(custom)
        field.configure(width=118, height=36)
        field.insert(0, value)
        field.pack(side="left")
        return field

    first = entry("From", first_day.isoformat())
    last = entry("To", last_day.isoformat())

    def apply_range():
        values = ("Custom Date Range", meal, first.get(), last.get())
        try:
            period(values[0], date.today(), *values[2:])
        except ValueError:
            hint.configure(text="Check dates and order (YYYY-MM-DD)", text_color=RED)
            return
        update(values)

    ui.button(custom, "Apply", apply_range, width=80, height=36).pack(side="left", padx=8, pady=4)
    hint = text(custom, "YYYY-MM-DD", 13)
    hint.pack(side="left")
    last.bind("<Return>", lambda e: apply_range())


def render(app, body, data):
    filters(app, body, data)
    from ui.student_management import bar,action
    row=bar(body)
    forecast=data["upcoming"]
    demand=f"{forecast['kind']}  {forecast['predicted']} guests / {forecast['kg']:.3f} kg" if forecast else "No saved forecast"
    rating,n=data["satisfaction"]
    score=f"{rating:.2f}/5 ({n})" if n else "N/A"
    error=f"{data['accuracy']['mae']:.2f}" if data["accuracy"] else "N/A"
    action(row,"Smart Prediction",lambda:app.navigate("Smart Prediction"),width=155)
    text(row,f"{demand}   ·   All-time MAE {error}   ·   Feedback {score}",13,NAVY,True,wraplength=490).pack(side="left")
    total, done = data["scheduled"], data["measured"]
    if not total:
        coverage = "No menu scheduled for this period"
    elif data["preparations"] < total:
        coverage = f"{done} of {data['preparations']} measured · {total-data['preparations']} without preparation"
    elif done < total:
        coverage = f"Partial · {done} of {total} waste records"
    else:
        coverage = f"Complete · {done} of {total} waste records"
    rate = data["percent"]
    loss = data["loss"]
    cash = money(loss)
    waste_note = "Not recorded" if not done else "No ratio" if rate is None else (
        f"{percentage(rate)}  ·  {classify(rate)} waste")
    cards = [
        ("Total Active Students", data["active"], "Current enrollment" if data["active"] else "No active students",
         "Student Management", GREEN),
        ("Confirmed Meals", data["confirmed"], "Meal bookings", "Calendar", SLATE),
        ("Actual Attendance", data["attended"], f"{data['confirmed']-data['finalized']} pending" if data["confirmed"] else "No attendance recorded",
         "Meal Attendance", SLATE),
        ("Food Prepared", kg(data["prepared"]) + (" kg" if data["prepared"] is not None else ""), "All recorded preparation" if data["prepared"] is not None else "No preparation data",
         "Food Estimation", SLATE),
        ("Food Wasted", kg(data["wasted"]) + (" kg" if done else ""), waste_note, "Wastage Tracker",
         RED if classify(rate) == "High" else GREEN if classify(rate) == "Low" else SLATE),
        ("Estimated Financial Loss", cash, "Recorded waste cost" if done else "Awaiting measurements", "Cash", SLATE)]
    box = grid(body, 3)
    for i, (title, value, note, symbol, color) in enumerate(cards):
        metric(box, i, 3, title, str(value), note, symbol, color)
    heading(body, "Meal overview", coverage)
    rows = []
    for r in data["groups"]:
        if r["cancelled"]:
            rows.append([r["meal"], "—", "—", "—", "—", "—", "—", "Cancelled"])
            continue
        rows.append([r["meal"], r["menu"] if len(r["menu"])<90 else r["menu"][:85]+"…", str(r["confirmed"]), str(r["attended"]) if r["finalized"] else ("Pending" if r["confirmed"] else "—"),
                     kg(r["prepared"]) if r["prepared"] is not None else "Not Recorded",
                     kg(r["wasted"]) if r["wasted"] is not None else "Pending",
                     percentage(r["percent"]), r["status"] if r["scheduled"] else "No menu"])
    table(body, ["Meal type", "Menu", "Confirmed", "Attended", "Prepared (kg)", "Wasted (kg)",
                 "Waste %", "Status"], rows, [85, 160, 86, 78, 105, 94, 70, 112], True)
    statuses = [r["meal"]+" · "+r["preparation"] for r in data["groups"] if r["preparation"]]
    if statuses:
        text(body,"Preparation    "+"     |     ".join(statuses),13,NAVY,True,wraplength=650).pack(anchor="w",padx=12,pady=6)
    heading(body, "Quick actions", "More tools coming soon")
    actions = grid(body, 3)
    for i, (name, page) in enumerate(ACTIONS):
        ui.button(actions, name, lambda p=page: app.navigate(p), "primary" if page == "Add Student" else "secondary", height=38).grid(
            row=i//3, column=i%3, sticky="ew", padx=6, pady=4)

