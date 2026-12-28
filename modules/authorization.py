"""Service permissions. Student targets are always bound to the session."""
from modules.password_manager import Denied

SHARED = {"Change password", "Logout"}
PERMISSIONS = {
    "admin": SHARED | {"Admin dashboard", "Student Management", "Food Menu",
                       "Meal Attendance", "Food Estimation", "Food preparation",
                       "Wastage Tracker", "Analytics", "Smart Prediction", "Reports", "Feedback",
                       "Settings", "Reset student password"},
    "student": SHARED | {"Settings", "Student dashboard", "Student profile", "Today's menu",
                         "Meal schedule", "Confirm booking", "Cancel booking",
                         "Attendance history", "Food feedback"},
}


def require(session, action, student_id=None):
    if not session or action not in PERMISSIONS.get(session.role, set()):
        raise Denied("Access denied.")
    if session.must_change and action not in SHARED:
        raise Denied("Change your temporary password first.")
    if session.role == "student" and (session.student_id is None or
            student_id is not None and student_id != session.student_id):
        raise Denied("Access denied.")

