"""Make room on the logger's card. Runs each night after daily_summary.py."""
import datetime
import os

KEEP_DAYS = 30

limit = datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)
for name in sorted(os.listdir("data")):
    day = datetime.datetime.strptime(name, "%Y-%m-%d.csv").date()
    if day < limit:
        os.remove(os.path.join("data", name))
