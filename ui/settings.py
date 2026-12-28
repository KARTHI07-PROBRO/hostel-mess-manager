from ui import components as ui
from ui.dashboard import panel, text, heading, separator
from ui.theme import NAVY, SLATE


def render(app, body, details):
    heading(body, "Account details")
    info = panel(body)
    info.pack(fill="x", padx=6)
    rows = [("Full name", details["name"]), ("Username", details["username"]),
            ("Role", "Administrator" if details["role"] == "admin" else "Student")]
    if details["role"] == "student":
        rows.extend([("Registration number", details["registration_number"]),
                     ("Room number", details["room_number"]), ("Department", details["department"]),
                     ("Academic year", details["academic_year"])])
    for i, (key, value) in enumerate(rows):
        if i:
            separator(info)
        line = ui.frame(info)
        line.pack(fill="x", padx=20, pady=9)
        text(line, key, width=210).pack(side="left")
        text(line, str(value), 15, NAVY, True, wraplength=450).pack(side="left")
    heading(body, "Security")
    actions = ui.frame(body)
    actions.pack(fill="x", padx=6)
    for title, style in (("Change password", "primary"), ("Reset student password", "secondary"),
                         ("Logout", "danger")):
        if title.startswith("Reset") and details["role"] != "admin":
            continue
        ui.button(actions, title, lambda t=title: app.navigate(t), style, 188, 40).pack(
            side="left", padx=10, pady=16)
    heading(body, "About this application")
    text(body, "Hostel Mess Management and Food Wastage Tracker   ·   Offline desktop",
         14, SLATE).pack(anchor="w", padx=8)
