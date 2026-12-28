from datetime import datetime, date

from ui import components as ui
from ui.dashboard import chip, grid, heading, metric, panel, text, separator
from ui.theme import RED, GREEN, SLATE, NAVY, WHITE


def profile_line(body, person):
    info = panel(body)
    info.pack(fill="x", padx=6, pady=(2, 8))
    identity = ui.frame(info)
    identity.pack(side="left", padx=16, pady=8)
    text(identity, person["full_name"], 18, NAVY, True, wraplength=204).pack(anchor="w")
    text(identity, "Username: " + person["username"], 13, SLATE, wraplength=204).pack(anchor="w")
    details = (f'{person["registration_number"]}    ·    Room {person["room_number"]}    ·    '
               f'{person["department"]}    ·    Year {person["academic_year"]}')
    text(info, details, 14, wraplength=438).pack(side="right", padx=16, pady=8)


def today(body, meals):
    heading(body, "Today’s menu", "Manage your choices in Meal Booking")
    cards = grid(body, 3)
    for index, meal in enumerate(meals):
        card = panel(cards)
        card.grid(row=0, column=index, sticky="nsew", padx=6, pady=2)
        row = meal["record"]
        head = ui.frame(card)
        head.pack(fill="x", padx=12, pady=(12, 4))
        text(head, meal["meal"], 16, NAVY, True).pack(side="left")
        if row and row["is_cancelled"]:
            text(head, "  Cancelled  ", 12, WHITE, True, fg_color=RED, corner_radius=7).pack(side="right")
        else:
            chip(head, meal["status"]).pack(side="right")
        text(card, row["food_items"] if row else "No menu scheduled", 15,
             NAVY, True, wraplength=212).pack(anchor="w", padx=14, pady=8)
        deadline, status = "—", "—"
        if row:
            stamp = datetime.fromisoformat(row["booking_deadline"])
            if stamp.tzinfo:
                stamp = stamp.astimezone()
            deadline = stamp.strftime("%d %b, %I:%M %p")
            if row["booking_status"] == "Confirmed":
                status = {1: "Present", 0: "Absent", None: "Pending"}[row["attended"]]
        text(card, "Deadline   " + deadline, 13).pack(anchor="w", padx=14)
        text(card, "Attendance   " + status, 13).pack(anchor="w", padx=14, pady=(2, 12))


def lists(body, data, only=None):
    names = [only] if only else ["Upcoming meals", "Attendance history"]
    box = grid(body, len(names))
    for col, name in enumerate(names):
        upcoming = name == "Upcoming meals"
        rows = data["schedule" if upcoming else "history"]
        card = panel(box)
        card.grid(row=0, column=col, padx=6, sticky="nsew")
        text(card, name, 18, NAVY, True).pack(anchor="w", padx=16, pady=12)
        if not rows:
            empty = "No upcoming meals available" if upcoming else "No attendance recorded"
            text(card, empty).pack(anchor="w", padx=16, pady=(0, 20))
        for r in rows:
            separator(card)
            line = ui.frame(card)
            line.pack(fill="x", padx=14, pady=7)
            day = date.fromisoformat(r["meal_date"]).strftime("%d %b")
            text(line, day + "   " + r["meal_type"], 14, NAVY, True).pack(side="left")
            if upcoming:
                text(line, r["food_items"], 13, wraplength=185).pack(side="right")
            else:
                chip(line, "Present" if r["attended"] else "Absent").pack(side="right")


def render(app, body, data):
    if app.screen == "Today's menu":
        return today(body, data["meals"])
    profile_line(body, data["person"])
    from ui.student_management import action,bar
    row=bar(body)
    def open_feedback(history):
        app.personal_history=history
        app.navigate("Food feedback")
    app.layout.inbox_button=action(row,"Submit Feedback",lambda:open_feedback(False),"primary",174)
    action(row,"Feedback history",lambda:open_feedback(True),width=165)
    app.layout.dashboard_badge=text(row,"",14,NAVY,True,corner_radius=6)
    app.layout.dashboard_badge.pack(side="left",padx=6)
    app.layout.set_pending(data["awaiting"])
    cards = grid(body, 4)
    rate = data["percent"]
    for i, (label, value, note, symbol) in enumerate([
            ("Confirmed today", data["confirmed"], "Meals", "Calendar"),
            ("Meals attended", data["monthly"], "This month", "Check"),
            ("Upcoming meals", data["upcoming"], "Future confirmations", "Clock"),
            ("Attendance", "Not Available" if rate is None else f"{rate:.1f}%", "Finalized bookings", "Analytics")]):
        metric(cards, i, 4, label, str(value), note, symbol, GREEN if i == 3 else SLATE)
    today(body, data["meals"])
    heading(body, "My schedule", "Next 3 meals   ·   Last 5 attendance records")
    lists(body, data)

