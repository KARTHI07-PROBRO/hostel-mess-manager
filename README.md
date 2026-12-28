# Hostel Mess Manager

An offline Windows desktop application for planning hostel meals and tracking food waste. Built with Python, CustomTkinter, SQLite and Matplotlib.

## Workflow

1. Create the first administrator account and store the recovery code privately.
2. Register students and schedule breakfast, lunch and dinner.
3. Students confirm meals before the booking deadline.
4. Review estimated demand, record actual preparation and finalize attendance.
5. Measure discarded food and review waste trends and estimated cost in rupees.
6. Request meal feedback from eligible students and export PDF, Excel or CSV reports.

Forecasts are advisory. Historical evaluation on demo data does not establish real-world accuracy.

## Run from source in Windows PowerShell

From the project folder with Python installed:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe main.py

Keep local databases, backups and exported reports private. Database files and backups are not encrypted by the application.
