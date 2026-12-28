"""Windows desktop entry. Keep packaged data out of the resource tree."""
import os
import sys
import logging
from pathlib import Path
from datetime import datetime

def main(path=None):
    frozen = getattr(sys, "frozen", False)
    if frozen:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HostelMessManager.Desktop")
        local = Path(os.environ["LOCALAPPDATA"])
        if not local.is_absolute():
            raise OSError("Local data is unavailable")
        home = local / "HostelMessManager"
        for folder in ("database", "backups", "reports", "logs", "config"):
            (home / folder).mkdir(parents=True, exist_ok=True)
        os.environ["MPLCONFIGDIR"] = str(home / "config")
        from logging.handlers import RotatingFileHandler
        logging.basicConfig(handlers=[RotatingFileHandler(home / "logs/startup.log", maxBytes=500000,
                                                         backupCount=2, encoding="utf8")],
                            format="%(asctime)s %(levelname)s %(message)s")
    from database.database import DB, initialize
    from modules.authentication import Auth
    from ui.components import window, logo, frame, label, NAVY, WHITE
    path = DB if path is None else Path(path)
    root = window()
    panel = frame(root, NAVY, 0)
    panel.pack(fill="both", expand=True)
    center = frame(panel, NAVY)
    center.place(relx=.5, rely=.5, anchor="center")
    logo(center).pack()
    label(center,"Hostel Mess Manager",30,WHITE,True).pack(pady=12)
    status = label(center,"Version 1.0.0   ·   Checking database…",15,WHITE)
    status.pack()
    root.protocol("WM_DELETE_WINDOW", lambda: None)
    root.update()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(initialize, path)
        while not job.done():
            root.update()
            from time import sleep
            sleep(.02)
        job.result()
    status.configure(text="Version 1.0.0   ·   Loading workspace…")
    root.update()
    from ui.application import Application
    panel.destroy()
    app = Application(root, Auth(path))
    from modules.maintenance import scheduled
    from datetime import datetime
    launch = datetime.now().astimezone().isoformat()
    def schedule(startup=False):
        if app.busy:
            root.after(5000, schedule, startup)
            return
        if Path(path).with_suffix(".reports.sqlite").exists():
            app.worker.submit(scheduled,path,datetime.now().astimezone(),startup,launch)
        root.after(60000, schedule)
    schedule(True)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logging.error("Startup failure (%s)", type(error).__name__)
        if getattr(sys,"frozen",False):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,
                "The application could not start. Check folder access and available disk space. "
                "Keep your database and backups intact. Check the HostelMessManager logs folder in Local AppData.",
                "Hostel Mess Manager",16)
            sys.exit(1)
        raise
