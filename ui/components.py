import tkinter as tk
from pathlib import Path
from PIL import Image

ICON = Path(__file__).resolve().parents[1] / "assets/icons/hostel_mess.ico"
import customtkinter as c
from config import MIN_SIZE, SIZE, TITLE
from ui.theme import (GREEN, NAVY, SUCCESS, BG, WHITE, AMBER, RED, INK,
                      SLATE, LINE, family)


def window():
    c.set_appearance_mode("light")
    root = c.CTk(fg_color=BG)
    root.title(TITLE)
    root.iconbitmap(default=str(ICON))
    root.after(350, lambda: root.iconbitmap(str(ICON)))
    root.geometry(SIZE + "+0+0")
    root.minsize(*MIN_SIZE)
    root.typeface = family(root)
    return root


def font(parent, size, bold=False):
    return c.CTkFont(family=parent.winfo_toplevel().typeface, size=size,
                     weight="bold" if bold else "normal")


def frame(parent, color=WHITE, radius=16, border=0):
    return c.CTkFrame(parent, fg_color=color, corner_radius=radius,
                      border_color=LINE, border_width=border)


def label(parent, text, size=15, color=INK, bold=False, **options):
    return c.CTkLabel(parent, text=text, font=font(parent, size, bold),
                      text_color=color, anchor="w", justify="left", height=size+6,
                      **options)


def button(parent, text, command, kind="primary", width=120, height=44):
    fill, fg, hover, edge = {
        "primary": (GREEN, WHITE, NAVY, GREEN),
        "secondary": (WHITE, NAVY, LINE, SLATE),
        "danger": (RED, WHITE, NAVY, RED),
        "link": (WHITE, GREEN, BG, WHITE),
        "nav": (NAVY, WHITE, GREEN, NAVY),
        "active": (GREEN, WHITE, GREEN, GREEN),
    }[kind]
    nav = kind in ("nav", "active")
    b = c.CTkButton(parent, text=text, command=command, width=width, height=height,
                    anchor="w" if nav else "center", corner_radius=8,
                    fg_color=fill, hover_color=hover, text_color=fg,
                    border_width=2, border_color=edge, font=font(parent, 14, True))
    tk.Frame.configure(b, takefocus=1)
    focus = AMBER if fg == WHITE else GREEN
    for event, color in [("<FocusIn>", focus), ("<FocusOut>", edge)]:
        tk.Frame.bind(b, event, lambda e, value=color: b.configure(border_color=value))
    for key in ("<Return>", "<space>"):
        tk.Frame.bind(b, key, lambda e: (b.invoke(), "break")[1])
    return b


def field(parent, password=False):
    entry = c.CTkEntry(parent, height=44, font=font(parent, 16), fg_color=WHITE,
                       text_color=INK, border_color=SLATE, border_width=2,
                       corner_radius=8, show="•" if password else "")
    entry._entry.configure(selectbackground=NAVY, selectforeground=WHITE)
    entry.bind("<FocusIn>", lambda e: entry.configure(border_color=GREEN))
    entry.bind("<FocusOut>", lambda e: entry.configure(border_color=SLATE))
    return entry


def badge(parent, text, success=False):
    return label(parent, "  ✓  " + text + "  " if success else "  ◇  " + text + "  ",
                 13, WHITE if success else INK, True,
                 fg_color=SUCCESS if success else AMBER, corner_radius=8)


def notify(target, message, error=False):
    target.configure(text=("!  " if error else "ⓘ  ") + message,
                     text_color=RED if error else NAVY)


def empty(parent, text):
    label(parent, "—   " + text, 14, SLATE).pack(anchor="w", padx=16, pady=(8, 16))


def card(parent, index, columns, title, message):
    box = frame(parent, border=1)
    box.grid(row=index//columns, column=index%columns, padx=8, pady=8, sticky="nsew")
    label(box, title, 16, NAVY, True).pack(anchor="w", padx=16, pady=(16, 0))
    empty(box, message)
    return box


def confirm(parent, question, accept):
    popup = c.CTkToplevel(parent, fg_color=WHITE)
    popup.title("Confirm")
    popup.transient(parent.winfo_toplevel())
    label(popup, question, wraplength=320).pack(padx=24, pady=24)

    def proceed():
        popup.destroy()
        accept()

    cancel = button(popup, "Cancel", popup.destroy, "secondary")
    cancel.pack(side="left", padx=16, pady=16)
    button(popup, "Confirm", proceed, "danger").pack(side="right", padx=16)
    popup.bind("<Escape>", lambda e: popup.destroy())
    popup.grab_set()
    popup.after(100, lambda: tk.Frame.focus_set(cancel))


def logo(parent):
    with Image.open(ICON.with_suffix(".png")) as source:
        mark = c.CTkImage(light_image=source.copy(), size=(88, 88))
    return c.CTkLabel(parent, text="", image=mark)



