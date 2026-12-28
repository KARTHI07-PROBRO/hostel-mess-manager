"""All application colours, including future chart styles."""
import tkinter.font as fonts

GREEN = "#166534"
NAVY = "#1E3A5F"
SUCCESS = "#15803D"
BG = "#F8FAFC"
WHITE = "#FFFFFF"
AMBER = "#F59E0B"
RED = "#B91C1C"
INK = "#1F2937"
SLATE = "#475569"
LINE = "#E2E8F0"
CHART = {"axes.facecolor": WHITE, "figure.facecolor": WHITE,
         "axes.edgecolor": SLATE, "text.color": INK, "axes.labelcolor": NAVY,
         "xtick.color": SLATE, "ytick.color": SLATE, "grid.color": LINE}
SERIES = (GREEN, NAVY, AMBER)


def family(root):
    available = fonts.families(root)
    return next((name for name in ("Segoe UI", "Arial", "DejaVu Sans")
                 if name in available), fonts.nametofont("TkDefaultFont").actual("family"))

